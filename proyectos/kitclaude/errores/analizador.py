"""Encuentra PATRONES de fallo (no casos sueltos) y pide a Claude reglas para evitarlos.

Ahorro de tokens:
- El agrupamiento por firma es local (0 tokens).
- Sólo los grupos con >= min_repeticiones llegan a Claude, todos en UNA sola llamada,
  con pocos ejemplos recortados y con el modelo barato, sin herramientas.
"""
from __future__ import annotations

from collections import defaultdict

from ..nucleo import claude
from ..nucleo.presupuesto import Presupuesto
from ..nucleo.seguridad.inyeccion import envolver
from . import reglas
from .registro import leer_fallos

PROMPT = """Analiza patrones de fallo repetidos de un agente que programa en tareas automáticas.
Para cada patrón propone UNA regla corta, general y accionable que lo evite en tareas futuras
(no un arreglo puntual de un archivo). Si un patrón no amerita regla, omítelo.
Responde SOLO con JSON: [{{"patron": "p1", "regla": "...", "razon": "..."}}]

{patrones}"""


def agrupar(fallos: list[dict]) -> dict[str, list[dict]]:
    grupos: dict[str, list[dict]] = defaultdict(list)
    for f in fallos:
        grupos[f["firma"]].append(f)
    return dict(grupos)


def patrones_repetidos(ctx) -> dict[str, list[dict]]:
    """Grupos con suficientes fallos y que todavía no tienen una propuesta."""
    minimo = ctx.cfg["errores"]["min_repeticiones"]
    ya = {p.get("firma") for p in reglas.listar(ctx) if p["estado"] != reglas.RECHAZADA}
    return {firma: fs for firma, fs in agrupar(leer_fallos(ctx)).items()
            if len(fs) >= minimo and firma not in ya}


def _describir(i: int, firma: str, fallos: list[dict], max_ejemplos: int) -> str:
    tareas = sorted({f["tarea"] for f in fallos})
    ejemplos = []
    for f in fallos[-max_ejemplos:]:
        ejemplos.append(f"Tarea {f['tarea']} — respuesta de Claude: {f['respuesta'][:300]}\n"
                        f"Salida: {f['salida'][-600:]}")
    return (f"PATRÓN p{i}: {len(fallos)} fallos en tareas {', '.join(tareas)}\nFirma: {firma}\n"
            + envolver("\n---\n".join(ejemplos), f"fallos-p{i}"))


def analizar(ctx, presupuesto: Presupuesto | None = None) -> list[dict]:
    """Crea propuestas pendientes para los patrones nuevos. Devuelve las propuestas creadas."""
    grupos = patrones_repetidos(ctx)
    if not grupos:
        return []
    firmas = list(grupos)
    texto = "\n\n".join(_describir(i, f, grupos[f], ctx.cfg["errores"]["max_ejemplos"])
                        for i, f in enumerate(firmas, start=1))
    pres = presupuesto or Presupuesto("analisis", ctx.cfg["limites"]["costo_tarea_usd"])
    r = claude.ejecutar(ctx, PROMPT.format(patrones=texto), "analisis", pres)
    if not r.ok:
        raise RuntimeError(f"Claude no pudo analizar los fallos: {r.error}")
    nuevas = []
    for item in claude.extraer_json(r.texto):
        try:
            idx = int(str(item["patron"]).lstrip("pP")) - 1
            firma = firmas[idx]
        except (KeyError, ValueError, IndexError):
            continue
        if item.get("regla"):
            nuevas.append({"regla": item["regla"].strip(), "razon": item.get("razon", "").strip(),
                           "firma": firma, "fallos": len(grupos[firma])})
    return reglas.agregar_propuestas(ctx, nuevas)
