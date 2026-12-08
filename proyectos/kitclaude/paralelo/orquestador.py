"""Instancias en paralelo y elección de la mejor.

Orden de evaluación (de más a menos importante):
  1. ¿Pasa la verificación?
  2. ¿Pasa el chequeo de seguridad?
  3. ¿Hizo algún cambio? (no hacer nada no puede ganar)
  4. Tamaño del cambio: menos líneas y menos archivos es mejor.
Si los dos primeros empatan en 1-3 y su tamaño difiere menos del margen, Claude (modelo barato,
sin herramientas) actúa como juez comparando los diffs.

Ahorro de tokens: la investigación se hace UNA vez y se comparte; el gasto total de las N
instancias tiene un tope común y cada una recibe una parte; el juez sólo se llama si hay empate.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .. import investigacion
from ..nucleo import aprobacion, auditoria, claude, gitutil
from ..nucleo.presupuesto import LimiteExcedido, Presupuesto
from ..nucleo.seguridad import chequear
from ..nucleo.seguridad.inyeccion import envolver
from ..nucleo.verificacion import cola, verificar

ENFOQUES = {
    "simple": "Enfoque: simple. Haz el cambio más pequeño y directo que cumpla el criterio.",
    "robusto": "Enfoque: robusto. Prioriza manejo de errores, casos borde y pruebas.",
    "diseno": "Enfoque: diseno. Prioriza un diseño claro: buenos nombres, funciones cohesivas, fácil de extender.",
}

PROMPT_JUEZ = """Eres juez de código. Dos soluciones a la misma tarea pasan los tests y el chequeo de seguridad.
Elige la más clara, correcta y fácil de mantener. Responde SOLO con JSON: {{"ganador": "A", "razon": "una frase"}}

TAREA: {tarea}

DIFF A (enfoque {ea}):
{da}

DIFF B (enfoque {eb}):
{db}"""


@dataclass
class Candidato:
    enfoque: str
    ruta: Path
    rama: str
    respuesta: str = ""
    costo_usd: float = 0.0
    error: str = ""
    verif_ok: bool = False
    salida_verif: str = ""
    seg_ok: bool = False
    seguridad: str = ""
    archivos: int = 0
    lineas: int = 0

    def clave(self) -> tuple:
        return (self.verif_ok, self.seg_ok, self.lineas > 0, -self.lineas, -self.archivos)


@dataclass
class ResultadoParalelo:
    id: str
    tarea: str
    base: str
    candidatos: list[Candidato]
    ganador: Candidato | None
    razon: str
    costo_usd: float = 0.0
    avisos: list[str] = field(default_factory=list)


def _prompt(tarea: str, enfoque: str, brief: str, comando: str) -> str:
    partes = [f"TAREA: {tarea}", ENFOQUES.get(enfoque, f"Enfoque: {enfoque}."),
              f"Se verificará con: `{comando}`"]
    if brief:
        partes.append("Investigación previa:\n" + envolver(brief, "investigacion"))
    partes.append("Al terminar, responde en máximo 3 líneas qué cambiaste.")
    return "\n\n".join(partes)


def _evaluar(ctx, c: Candidato, base: str, comando: str, timeout: float) -> None:
    c.archivos, c.lineas = gitutil.estadisticas(c.ruta, base)
    c.verif_ok, salida = verificar(comando, c.ruta, timeout, ctx.cfg["seguridad"].get("comandos_prohibidos_extra", []))
    c.salida_verif = cola(salida, 500)
    if c.verif_ok:
        informe = chequear(ctx, c.ruta, base)
        c.seg_ok, c.seguridad = informe.ok, informe.texto()


def empatados(a: Candidato, b: Candidato, margen: float) -> bool:
    if a.clave()[:3] != b.clave()[:3] or not (a.verif_ok and a.seg_ok):
        return False
    return abs(a.lineas - b.lineas) <= margen * max(a.lineas, b.lineas, 1)


def _diff(c: Candidato, base: str, maximo: int = 6000) -> str:
    gitutil.preparar(c.ruta)
    return cola(gitutil.git(c.ruta, "diff", "--cached", base), maximo)


def juzgar(ctx, a: Candidato, b: Candidato, tarea: str, base: str, pres: Presupuesto) -> tuple[Candidato, str]:
    prompt = PROMPT_JUEZ.format(tarea=tarea, ea=a.enfoque, eb=b.enfoque,
                                da=envolver(_diff(a, base), f"diff-{a.enfoque}"),
                                db=envolver(_diff(b, base), f"diff-{b.enfoque}"))
    r = claude.ejecutar(ctx, prompt, "juez", pres)
    try:
        veredicto = claude.extraer_json(r.texto)
        elegido = b if str(veredicto.get("ganador", "A")).strip().upper().startswith("B") else a
        return elegido, f"Empate en verificación, seguridad y tamaño; el juez eligió: {veredicto.get('razon', '')}"
    except (ValueError, AttributeError):
        return a, "Empate; el juez no respondió con claridad, se eligió el cambio más chico."


def elegir(ctx, candidatos: list[Candidato], tarea: str, base: str, pres: Presupuesto) -> tuple[Candidato | None, str]:
    orden = sorted(candidatos, key=lambda c: c.clave(), reverse=True)
    mejor = orden[0]
    if not mejor.verif_ok:
        return None, "Ninguna instancia pasó la verificación."
    if not mejor.seg_ok:
        return None, "Las que pasaron la verificación no pasaron el chequeo de seguridad."
    if mejor.lineas == 0:
        return None, "Ninguna instancia hizo cambios."
    segundo = orden[1] if len(orden) > 1 else None
    if segundo and empatados(mejor, segundo, ctx.cfg["paralelo"]["margen_empate"]):
        try:
            return juzgar(ctx, mejor, segundo, tarea, base, pres)
        except LimiteExcedido:
            return mejor, "Empate; juez omitido por el tope de gasto, se eligió el cambio más chico."
    razon = (f"Pasa verificación y seguridad con el cambio más chico: "
             f"{mejor.lineas} líneas en {mejor.archivos} archivos")
    if segundo:
        razon += f" (siguiente: '{segundo.enfoque}', {segundo.lineas} líneas"
        razon += ")" if segundo.verif_ok else ", no pasó la verificación)"
    return mejor, razon + "."


def ejecutar(ctx, tarea: str, n: int | None = None, verificacion: str | None = None,
             usar_investigacion: bool | None = None, salida: Callable[[str], None] = print) -> ResultadoParalelo:
    if gitutil.git(ctx.raiz, "status", "--porcelain").strip():
        raise ValueError("Hay cambios sin commitear: commitéalos antes, así la fusión es limpia.")
    cfg, lim = ctx.cfg, ctx.cfg["limites"]
    base = gitutil.head(ctx.raiz)
    ident = time.strftime("%Y%m%d-%H%M%S")
    enfoques = cfg["paralelo"]["enfoques"][: n or len(cfg["paralelo"]["enfoques"])]
    comando = verificacion or cfg["andamiaje"]["verificacion"]
    pres = Presupuesto("paralelo", lim["costo_paralelo_usd"], lim["tiempo_paralelo_seg"])
    usar_inv = cfg["andamiaje"]["usar_investigacion"] if usar_investigacion is None else usar_investigacion

    brief = investigacion.investigar(ctx, tarea, pres) if usar_inv else ""

    candidatos = []
    for e in enfoques:
        c = Candidato(e, ctx.estado / "worktrees" / f"{ident}-{e}", f"kit/{ident}/{e}")
        gitutil.worktree_agregar(ctx.raiz, c.ruta, c.rama, base)
        candidatos.append(c)
    tope = pres.restante_usd() / len(candidatos)  # cada instancia recibe su parte del tope
    salida(f"Lanzando {len(candidatos)} instancias: {', '.join(enfoques)} (tope US${tope:.2f} c/u)")

    def correr(c: Candidato):
        try:
            r = claude.ejecutar(ctx, _prompt(tarea, c.enfoque, brief, comando), "codigo", pres,
                                cwd=c.ruta, tope_usd=tope)
            c.respuesta, c.costo_usd = r.texto, r.costo_usd
        except LimiteExcedido as e:
            c.error = str(e)

    with ThreadPoolExecutor(max_workers=len(candidatos)) as ex:
        list(ex.map(correr, candidatos))

    avisos = [f"{c.enfoque}: {c.error}" for c in candidatos if c.error]
    for c in candidatos:
        _evaluar(ctx, c, base, comando, min(cfg["andamiaje"]["tiempo_verificacion_seg"], 600))
    ganador, razon = elegir(ctx, candidatos, tarea, base, pres)

    res = ResultadoParalelo(ident, tarea, base, candidatos, ganador, razon, round(pres.gastado, 4), avisos)
    ctx.ruta("paralelo", f"{ident}.json").write_text(
        json.dumps(asdict(res), indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    auditoria.registrar(ctx, "paralelo", id=ident, ganador=ganador.enfoque if ganador else None,
                        razon=razon, costo_usd=res.costo_usd, avisos=avisos)
    return res


def mostrar(res: ResultadoParalelo) -> str:
    lineas = [f"{'enfoque':<10} {'verif':<6} {'seguridad':<10} {'archivos':>8} {'líneas':>7} {'costo':>8}"]
    for c in res.candidatos:
        seg = "-" if not c.verif_ok else ("ok" if c.seg_ok else "FALLA")
        lineas.append(f"{c.enfoque:<10} {'ok' if c.verif_ok else 'FALLA':<6} {seg:<10} "
                      f"{c.archivos:>8} {c.lineas:>7} {c.costo_usd:>8.3f}")
    lineas.append(f"\nGanador: {res.ganador.enfoque if res.ganador else 'ninguno'}")
    lineas.append(f"Razón: {res.razon}")
    lineas.append(f"Costo total: US${res.costo_usd:.3f}")
    lineas += [f"Aviso: {a}" for a in res.avisos]
    return "\n".join(lineas)


def aplicar(ctx, res: ResultadoParalelo, confirmar: Callable[[str], bool] | None = None,
            salida: Callable[[str], None] = print) -> bool:
    """Fusiona el ganador y limpia las copias, cada cosa SOLO con aprobación."""
    confirmar = confirmar or aprobacion.confirmar
    salida(mostrar(res))
    fusionado = False
    g = res.ganador
    if g and confirmar(f"¿Fusionar la versión '{g.enfoque}' en tu rama actual?"):
        if gitutil.git(ctx.raiz, "status", "--porcelain").strip():
            salida("No se fusiona: tu rama tiene cambios sin commitear.")
        else:
            gitutil.commit(g.ruta, f"kit paralelo ({g.enfoque}): {res.tarea[:60]}")
            try:
                gitutil.git(ctx.raiz, "merge", "--no-ff", "-m", f"kit: fusiona {g.rama}", g.rama)
                fusionado = True
                auditoria.registrar(ctx, "fusion", rama=g.rama, commit=gitutil.head(ctx.raiz))
                salida(f"Fusionado: {g.rama}")
            except gitutil.ErrorGit as e:
                gitutil.git(ctx.raiz, "merge", "--abort", check=False)
                salida(f"La fusión falló y se deshizo: {e}")

    descartables = [c for c in res.candidatos if c is not g or fusionado]
    if descartables and confirmar(f"¿Borrar {len(descartables)} copias (worktrees y ramas) descartadas?"):
        for c in descartables:
            gitutil.worktree_quitar(ctx.raiz, c.ruta, c.rama)
        auditoria.registrar(ctx, "limpieza", ramas=[c.rama for c in descartables])
        salida("Copias eliminadas.")
    elif g and not fusionado:
        salida(f"El ganador quedó en {g.ruta} (rama {g.rama}) para que lo revises.")
    return fusionado
