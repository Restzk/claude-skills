"""Bucle principal del Sistema 1.

Por cada tarea pendiente:
  1. Punto de control = HEAD actual.
  2. (Opcional) investigación previa de solo lectura (Sistema 3), en caché.
  3. Sesión NUEVA de Claude con: tarea + criterio + reglas aprobadas (Sistema 2) + últimas notas.
  4. Verificación (tests/linter/build). Si pasa -> chequeo de seguridad -> commit de punto de control.
  5. Si falla -> se registra el fallo (Sistema 2) y se reintenta con la cola del error como contexto.
  6. Tras N intentos -> tarea bloqueada: se guarda un .patch con lo descartado y se vuelve al punto de control.
Si se supera un tope de costo o tiempo, se detiene, se vuelve al punto de control y se avisa.
"""
from __future__ import annotations

from typing import Callable

from .. import errores, investigacion
from ..nucleo import auditoria, claude, gitutil
from ..nucleo.presupuesto import LimiteExcedido, Presupuesto
from ..nucleo.seguridad import chequear
from ..nucleo.seguridad.inyeccion import envolver
from ..nucleo.verificacion import cola, verificar
from . import tareas as T


class ErrorEjecucion(Exception):
    pass


def construir_prompt(tarea: dict, total: int, comando: str, investigacion_txt: str,
                     reglas: str, notas: str, error: str | None) -> str:
    """Prompt compacto: sólo lo que esta tarea necesita (cada línea cuesta tokens)."""
    partes = [f"TAREA {tarea['id']} de {total}: {tarea['titulo']}"]
    if tarea.get("descripcion"):
        partes.append(tarea["descripcion"])
    partes += [f"Terminado cuando: {tarea['criterio']}", f"Se verificará con: `{comando}`"]
    if reglas:
        partes.append("Reglas del proyecto (aprobadas):\n" + reglas)
    if notas:
        partes.append("Progreso hasta ahora:\n" + notas)
    if investigacion_txt:
        partes.append("Investigación previa:\n" + envolver(investigacion_txt, "investigacion"))
    if error:
        partes.append("El intento anterior FALLÓ. Corrige a partir de esta salida:\n"
                      + envolver(error, "verificacion"))
    partes.append("Trabaja sólo en esta tarea. Al terminar, responde en máximo 3 líneas qué cambiaste.")
    return "\n\n".join(partes)


def _descartar(ctx, tarea: dict, checkpoint: str) -> str:
    parche = gitutil.guardar_descarte(ctx.raiz, checkpoint, ctx.ruta("descartes", f"{tarea['id']}.patch"))
    gitutil.volver_a(ctx.raiz, checkpoint)
    return str(parche)


def ejecutar_tarea(ctx, estado: dict, tarea: dict, total: Presupuesto, usar_investigacion: bool,
                   salida: Callable[[str], None] = print) -> str:
    cfg, lim = ctx.cfg["andamiaje"], ctx.cfg["limites"]
    checkpoint = gitutil.head(ctx.raiz)
    tarea.update(estado=T.EN_CURSO, checkpoint=checkpoint, intentos=0)
    T.guardar(ctx, estado)
    pres = Presupuesto(f"tarea {tarea['id']}", lim["costo_tarea_usd"], lim["tiempo_tarea_seg"], padre=total)
    comando = tarea.get("verificacion") or cfg["verificacion"]
    n_total = len(estado["tareas"])
    salida(f"> {tarea['id']} {tarea['titulo']}")

    try:
        brief = ""
        if usar_investigacion:
            brief = investigacion.investigar(
                ctx, f"{tarea['titulo']}\n{tarea.get('descripcion', '')}\n{tarea['criterio']}", pres)
        error = None
        for intento in range(1, cfg["reintentos"] + 1):
            tarea["intentos"] = intento
            T.guardar(ctx, estado)
            prompt = construir_prompt(tarea, n_total, comando, brief, errores.reglas_activas(ctx),
                                      T.ultimas_notas(ctx), error)
            resp = claude.ejecutar(ctx, prompt, "codigo", pres)
            ok, salida_v = verificar(comando, ctx.raiz, min(cfg["tiempo_verificacion_seg"], pres.restante_seg()),
                                     ctx.cfg["seguridad"].get("comandos_prohibidos_extra", []))
            tipo = "verificacion"
            if ok:
                informe = chequear(ctx, ctx.raiz, checkpoint)
                if informe.ok:
                    sha = gitutil.commit(ctx.raiz, f"kit: {tarea['id']} {tarea['titulo']}")
                    tarea.update(estado=T.HECHA, commit=sha, costo_usd=round(pres.gastado, 4))
                    T.guardar(ctx, estado)
                    errores.registrar_intento(ctx, tarea["id"], True)
                    auditoria.registrar(ctx, "punto_de_control", tarea=tarea["id"], commit=sha)
                    T.anotar_progreso(ctx, f"{tarea['id']} hecha (intento {intento}): {resp.texto.strip()[:200]}")
                    salida(f"  OK en el intento {intento} (US${pres.gastado:.3f})")
                    return T.HECHA
                salida_v, tipo = informe.texto(), "seguridad"
            errores.registrar_fallo(ctx, tarea["id"], prompt, resp.texto, salida_v, tipo, intento)
            errores.registrar_intento(ctx, tarea["id"], False)
            error = cola(salida_v, cfg["max_caracteres_error"])
            salida(f"  intento {intento} falló ({tipo})")

        parche = _descartar(ctx, tarea, checkpoint)
        tarea.update(estado=T.BLOQUEADA, ultimo_error=(error or "")[-500:], descarte=parche)
        T.guardar(ctx, estado)
        T.anotar_progreso(ctx, f"{tarea['id']} BLOQUEADA tras {cfg['reintentos']} intentos; se volvió a {checkpoint[:8]}.")
        salida(f"  BLOQUEADA. Cambios descartados guardados en {parche}")
        return T.BLOQUEADA

    except LimiteExcedido as e:
        parche = _descartar(ctx, tarea, checkpoint)
        tarea.update(estado=T.DETENIDA, motivo=str(e), descarte=parche)
        T.guardar(ctx, estado)
        T.anotar_progreso(ctx, f"{tarea['id']} DETENIDA: {e}")
        auditoria.registrar(ctx, "limite_excedido", tarea=tarea["id"], motivo=str(e))
        salida(f"  DETENIDO: {e}")
        return T.DETENIDA


def ejecutar(ctx, usar_investigacion: bool | None = None, reintentar_bloqueadas: bool = False,
             salida: Callable[[str], None] = print) -> dict:
    """Ejecuta (o retoma) todas las tareas pendientes. Devuelve el conteo por estado."""
    estado = T.cargar(ctx)
    if not estado["tareas"]:
        raise ErrorEjecucion("No hay tareas: primero corre `kit plan <especificacion.md>`.")
    if not T.sello_valido(ctx, estado):
        raise ErrorEjecucion("Las tareas o sus comandos de verificación cambiaron desde que se aprobó el plan "
                             "(.kit/tareas.json no coincide con su sello). Revísalo y vuelve a correr `kit plan`.")
    if not gitutil.es_repo(ctx.raiz):
        raise ErrorEjecucion("El proyecto debe ser un repositorio git (los puntos de control son commits).")
    if gitutil.git(ctx.raiz, "status", "--porcelain").strip():
        raise ErrorEjecucion("Hay cambios sin commitear. Commitéalos o guárdalos (git stash) antes de empezar: "
                             "el kit vuelve a los puntos de control y podría descartarlos.")
    cfg = ctx.cfg["andamiaje"]
    usar_inv = cfg["usar_investigacion"] if usar_investigacion is None else usar_investigacion
    total = Presupuesto("corrida", ctx.cfg["limites"]["costo_ejecucion_usd"])

    for tarea in estado["tareas"]:
        if tarea["estado"] == T.HECHA:
            continue
        if tarea["estado"] == T.BLOQUEADA and not reintentar_bloqueadas:
            salida(f"{tarea['id']} sigue bloqueada (usa --reintentar-bloqueadas). Se detiene la corrida.")
            break
        resultado = ejecutar_tarea(ctx, estado, tarea, total, usar_inv, salida)
        if resultado == T.DETENIDA or (resultado == T.BLOQUEADA and cfg["detener_si_bloqueada"]):
            break
    conteo = T.resumen(estado)
    salida(f"Resumen: {conteo} | gasto de la corrida: US${total.gastado:.3f}")
    return conteo
