"""Línea de comandos `kit`. Cada sistema se puede usar solo o combinado.

  kit init                          crea kit.toml y revisa herramientas instaladas
  kit plan spec.md                  Sistema 1: divide la especificación en tareas
  kit ejecutar                      Sistema 1 (+2 y 3): ejecuta/retoma las tareas
  kit estado                        tareas, gasto y bloqueos
  kit investigar "tarea"            Sistema 3: resumen de solo lectura
  kit errores analizar|listar|aprobar ID|rechazar ID|metricas   Sistema 2
  kit paralelo "tarea" [--n 3]      Sistema 4
  kit seguridad [--base REF]        chequeo de seguridad de los cambios actuales
  kit auditoria                     resumen del registro de auditoría
"""
from __future__ import annotations

import argparse
import importlib.util
import shutil
import sys
from pathlib import Path

from .andamiaje import ejecutor, planificador, tareas
from .andamiaje.ejecutor import ErrorEjecucion
from .errores import analizador, metricas, reglas
from .investigacion import investigar
from .nucleo import aprobacion, auditoria, gitutil
from .nucleo.config import RUTA_DEFECTO, Contexto
from .nucleo.presupuesto import LimiteExcedido
from .nucleo.seguridad import chequear
from .paralelo import orquestador


def _init(ctx, _args) -> int:
    destino = ctx.raiz / "kit.toml"
    if destino.exists():
        print(f"Ya existe {destino}")
    else:
        shutil.copy(RUTA_DEFECTO, destino)
        print(f"Creado {destino} con valores seguros por defecto.")
    revisiones = {
        "git (repositorio)": gitutil.es_repo(ctx.raiz),
        "claude (Claude Code)": bool(shutil.which(ctx.cfg["claude"]["comando"][0])),
        "semgrep (análisis estático)": bool(shutil.which("semgrep")),
        "bandit (análisis estático Python)": bool(importlib.util.find_spec("bandit") or shutil.which("bandit")),
        "pip-audit (vulnerabilidades)": bool(importlib.util.find_spec("pip_audit") or shutil.which("pip-audit")),
    }
    for nombre, ok in revisiones.items():
        print(f"  [{'ok' if ok else 'falta'}] {nombre}")
    if not (revisiones["semgrep (análisis estático)"] or revisiones["bandit (análisis estático Python)"]):
        print("Sin escáner estático los commits se bloquean (escaner_obligatorio = true).\n"
              "Instala: pip install \"kitclaude[seguridad]\"  (Bandit + pip-audit)  o Semgrep.")
    print("El estado del kit se guarda en .kit/ (excluido de git automáticamente).")
    return 0


def _plan(ctx, args) -> int:
    estado = tareas.cargar(ctx)
    if any(t["estado"] != tareas.HECHA for t in estado["tareas"]) and not args.reemplazar:
        print("Ya hay un plan con tareas sin terminar. Usa --reemplazar para descartarlo.")
        return 1
    spec = Path(args.spec).read_text(encoding="utf-8")
    lista = planificador.planificar(ctx, spec)
    for t in lista:
        verif = f"\n     verificación propia: {t['verificacion']}" if t["verificacion"] else ""
        print(f"  {t['id']}. {t['titulo']}\n     terminado cuando: {t['criterio']}{verif}")
    # Los comandos de verificación propios los escribió Claude: se ejecutan sólo si los apruebas.
    if any(t["verificacion"] for t in lista) and not aprobacion.confirmar(
            "¿Aceptas los comandos de verificación propios que propuso Claude?"):
        estado = tareas.cargar(ctx)
        for t in estado["tareas"]:
            t["verificacion"] = None
        tareas.guardar(ctx, estado)
        tareas.sellar(ctx, estado)
        print("Se usará el comando general de kit.toml para todas las tareas.")
    print(f"\n{len(lista)} tareas guardadas en .kit/tareas.json. Revisa el plan y corre `kit ejecutar`.")
    return 0


def _ejecutar(ctx, args) -> int:
    conteo = ejecutor.ejecutar(ctx, usar_investigacion=False if args.sin_investigacion else None,
                               reintentar_bloqueadas=args.reintentar_bloqueadas)
    return 0 if set(conteo) == {tareas.HECHA} else 2


def _estado(ctx, _args) -> int:
    estado = tareas.cargar(ctx)
    for t in estado["tareas"]:
        extra = f" — {t.get('motivo') or t.get('ultimo_error', '')[:80]}" if t["estado"] in ("bloqueada", "detenida") else ""
        print(f"  {t['id']:<4} {t['estado']:<10} intentos={t.get('intentos', 0)}  {t['titulo']}{extra}")
    r = auditoria.resumen(ctx)
    print(f"\nSesiones: {r['sesiones']} | gasto total: US${r['costo_total_usd']} | por fase: {r['costo_por_fase']}")
    pendientes = reglas.listar(ctx, reglas.PENDIENTE)
    if pendientes:
        print(f"Hay {len(pendientes)} reglas propuestas esperando tu aprobación: `kit errores listar`.")
    return 0


def _investigar(ctx, args) -> int:
    print(investigar(ctx, args.tarea))
    return 0


def _errores(ctx, args) -> int:
    if args.accion == "analizar":
        creadas = analizador.analizar(ctx)
        if not creadas:
            print("No hay patrones nuevos (se necesitan "
                  f"{ctx.cfg['errores']['min_repeticiones']} fallos con la misma firma).")
        for p in creadas:
            print(f"  {p['id']} ({p['fallos']} fallos): {p['regla']}\n     razón: {p['razon']}")
        if creadas:
            print("\nNada se aplicó. Aprueba con `kit errores aprobar <ID>`.")
    elif args.accion == "listar":
        for p in reglas.listar(ctx):
            print(f"  {p['id']:<4} {p['estado']:<10} {p['regla']}")
    elif args.accion in ("aprobar", "rechazar"):
        if not args.id:
            print("Falta el ID de la propuesta (ej. P1).")
            return 1
        if args.accion == "aprobar":
            print("Regla aplicada." if reglas.aprobar(ctx, args.id) else "No se aplicó.")
        else:
            reglas.rechazar(ctx, args.id)
            print("Propuesta rechazada.")
    else:
        print(metricas.formatear(metricas.calcular(ctx)))
    return 0


def _paralelo(ctx, args) -> int:
    res = orquestador.ejecutar(ctx, args.tarea, n=args.n, verificacion=args.verificacion)
    orquestador.aplicar(ctx, res)
    return 0 if res.ganador else 2


def _seguridad(ctx, args) -> int:
    informe = chequear(ctx, ctx.raiz, args.base)
    print(informe.texto())
    for a in informe.estatico.avisos + informe.dependencias.avisos:
        print(f"  aviso: {a}")
    return 0 if informe.ok else 1


def _auditoria(ctx, _args) -> int:
    r = auditoria.resumen(ctx)
    print(f"Sesiones de Claude: {r['sesiones']}\nGasto total: US${r['costo_total_usd']}\n"
          f"Por fase: {r['costo_por_fase']}\nHerramientas usadas: {r['herramientas_usadas']}")
    for b in r["bloqueos"][-10:]:
        print(f"  BLOQUEADO {b['ts']} {b.get('herramienta', '')}: {b.get('detalle', '')[:80]} -> {b['bloqueado']}")
    print(f"Registro completo: {ctx.estado / 'auditoria.jsonl'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    p = argparse.ArgumentParser(prog="kit", description="Kit para hacer a Claude Code más confiable en tareas largas.")
    p.add_argument("--proyecto", help="carpeta del proyecto (por defecto, la actual)")
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("init", help="crea kit.toml y revisa herramientas")
    s = sub.add_parser("plan", help="Sistema 1: divide una especificación en tareas")
    s.add_argument("spec")
    s.add_argument("--reemplazar", action="store_true")
    s = sub.add_parser("ejecutar", help="Sistema 1: ejecuta o retoma las tareas")
    s.add_argument("--sin-investigacion", action="store_true")
    s.add_argument("--reintentar-bloqueadas", action="store_true")
    sub.add_parser("estado", help="estado de las tareas y gasto")
    s = sub.add_parser("investigar", help="Sistema 3: investigación de solo lectura")
    s.add_argument("tarea")
    s = sub.add_parser("errores", help="Sistema 2: análisis de errores y reglas")
    s.add_argument("accion", choices=["analizar", "listar", "aprobar", "rechazar", "metricas"])
    s.add_argument("id", nargs="?")
    s = sub.add_parser("paralelo", help="Sistema 4: instancias en paralelo")
    s.add_argument("tarea")
    s.add_argument("--n", type=int)
    s.add_argument("--verificacion")
    s = sub.add_parser("seguridad", help="chequeo de seguridad de los cambios")
    s.add_argument("--base", default="HEAD")
    sub.add_parser("auditoria", help="resumen del registro de auditoría")
    args = p.parse_args(argv)

    ctx = Contexto.crear(Path(args.proyecto) if args.proyecto else None)
    acciones = {"init": _init, "plan": _plan, "ejecutar": _ejecutar, "estado": _estado,
                "investigar": _investigar, "errores": _errores, "paralelo": _paralelo,
                "seguridad": _seguridad, "auditoria": _auditoria}
    try:
        return acciones[args.comando](ctx, args)
    except LimiteExcedido as e:
        print(f"DETENIDO por límite de gasto/tiempo: {e}", file=sys.stderr)
        return 3
    except (ErrorEjecucion, ValueError, RuntimeError, KeyError, FileNotFoundError, gitutil.ErrorGit) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
