"""Divide una especificación en tareas pequeñas con criterio de terminado verificable.

Una sola sesión, sin herramientas (permisos mínimos y menos tokens): sólo texto -> JSON.
"""
from __future__ import annotations

from ..nucleo import claude
from ..nucleo.presupuesto import Presupuesto
from . import tareas

PROMPT = """Divide la especificación en tareas pequeñas (máximo {maximo}), en orden de ejecución.
Cada tarea debe poder terminarse en una sesión y tener un criterio de terminado verificable con un comando.
Responde SOLO con JSON, sin texto adicional:
[{{"titulo": "...", "descripcion": "...", "criterio": "...", "verificacion": null}}]
"verificacion": un comando de shell sólo si el general (`{verificacion}`) no sirve para esa tarea; si no, null.

ESPECIFICACIÓN:
{spec}"""


def planificar(ctx, spec: str, presupuesto: Presupuesto | None = None) -> list[dict]:
    cfg = ctx.cfg["andamiaje"]
    pres = presupuesto or Presupuesto("plan", ctx.cfg["limites"]["costo_tarea_usd"],
                                      ctx.cfg["limites"]["tiempo_tarea_seg"])
    prompt = PROMPT.format(maximo=cfg["max_tareas"], verificacion=cfg["verificacion"], spec=spec.strip())
    r = claude.ejecutar(ctx, prompt, "plan", pres)
    if not r.ok:
        raise RuntimeError(f"Claude no pudo planificar: {r.error}")
    crudas = claude.extraer_json(r.texto)
    if not isinstance(crudas, list) or not crudas:
        raise ValueError("El plan no es una lista de tareas")

    lista = []
    for i, t in enumerate(crudas[: cfg["max_tareas"]], start=1):
        if not t.get("titulo") or not t.get("criterio"):
            raise ValueError(f"La tarea {i} no tiene título o criterio de terminado")
        lista.append({
            "id": f"T{i}", "titulo": t["titulo"].strip(), "descripcion": t.get("descripcion", "").strip(),
            # El comando propio que sugiere Claude NO se activa solo: queda como propuesta hasta
            # que el usuario lo apruebe (cli._plan -> tareas.aprobar_verificaciones).
            "criterio": t["criterio"].strip(), "verificacion": None,
            "verificacion_propuesta": t.get("verificacion") or None,
            "estado": tareas.PENDIENTE, "intentos": 0,
        })
    estado = {"spec": spec, "tareas": lista}
    tareas.guardar(ctx, estado)
    tareas.sellar(ctx, estado)
    tareas.anotar_progreso(ctx, f"Plan creado con {len(lista)} tareas (costo US${r.costo_usd:.3f}).")
    return lista
