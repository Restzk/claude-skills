"""Registro de fallos e intentos (sin tokens: todo local).

.kit/fallos.jsonl    -> un fallo por línea: tarea, prompt, respuesta de Claude, salida, firma.
.kit/intentos.jsonl  -> cada intento (éxito o fallo) con la versión de reglas vigente: base de las métricas.
"""
from __future__ import annotations

import json
import re

from ..nucleo.auditoria import registrar_en
from . import reglas

_LINEA_ERROR = re.compile(
    r"(error|exception|traceback|failed|fail:|assert|cannot|could not|not found|no such|"
    r"undefined|denied|falló|fallo|bloqueado|secreto|estático|dependencia)", re.IGNORECASE)


def firma(salida: str, tipo: str) -> str:
    """Firma normalizada del error: agrupa fallos "iguales" aunque cambien números o rutas.

    Ej.: 'AssertionError: 3 != 4 en C:/x/a.py' y 'AssertionError: 7 != 1 en /y/b.py'
    -> 'verificacion: assertionerror: n != n en <ruta>'
    """
    lineas = [l.strip() for l in salida.splitlines() if l.strip()]
    candidatas = [l for l in lineas if _LINEA_ERROR.search(l)]
    linea = (candidatas[-1] if candidatas else (lineas[-1] if lineas else "sin salida"))
    if tipo == "seguridad" and len(candidatas) > 1:
        linea = candidatas[1]  # la primera es el encabezado "Chequeo de seguridad FALLÓ"
    n = linea.lower()
    n = re.sub(r"([a-z]:)?[\\/][\w.\\/ -]+", "<ruta>", n)
    n = re.sub(r"(['\"]).*?\1", "'…'", n)
    n = re.sub(r"0x[0-9a-f]+|\b\d+(\.\d+)?\b", "n", n)
    n = re.sub(r"\s+", " ", n).strip()
    return f"{tipo}: {n[:140]}"


def registrar_fallo(ctx, tarea_id: str, prompt: str, respuesta: str, salida: str,
                    tipo: str = "verificacion", intento: int = 1) -> dict:
    evento = {"tarea": tarea_id, "intento": intento, "tipo_fallo": tipo, "firma": firma(salida, tipo),
              "prompt": prompt, "respuesta": respuesta[:20000], "salida": salida[-20000:]}
    registrar_en(ctx.ruta("fallos.jsonl"), "fallo", **evento)
    return evento


def registrar_intento(ctx, tarea_id: str, ok: bool) -> None:
    registrar_en(ctx.ruta("intentos.jsonl"), "intento", tarea=tarea_id, ok=ok,
                 reglas_version=reglas.version(ctx))


def _leer(ruta) -> list[dict]:
    if not ruta.exists():
        return []
    return [json.loads(l) for l in ruta.read_text(encoding="utf-8").splitlines() if l.strip()]


def leer_fallos(ctx) -> list[dict]:
    return _leer(ctx.estado / "fallos.jsonl")


def leer_intentos(ctx) -> list[dict]:
    return _leer(ctx.estado / "intentos.jsonl")
