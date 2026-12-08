"""Registro de auditoría (punto 9 del chequeo de seguridad).

Cada evento (sesión de Claude, herramienta usada, comando bloqueado, commit, fusión...) se agrega
como una línea JSON a `.kit/auditoria.jsonl`. El archivo sólo crece: nunca se reescribe.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

_candado = threading.Lock()


def registrar_en(ruta: Path, tipo: str, **datos) -> None:
    evento = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "tipo": tipo, **datos}
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with _candado, open(ruta, "a", encoding="utf-8") as f:
        f.write(json.dumps(evento, ensure_ascii=False, default=str) + "\n")


def registrar(ctx, tipo: str, **datos) -> None:
    registrar_en(ctx.estado / "auditoria.jsonl", tipo, **datos)


def leer(ctx) -> list[dict]:
    ruta = ctx.estado / "auditoria.jsonl"
    if not ruta.exists():
        return []
    eventos = []
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        try:
            eventos.append(json.loads(linea))
        except json.JSONDecodeError:
            continue
    return eventos


def resumen(ctx) -> dict:
    """Totales para `kit auditoria`: sesiones, costo y comandos bloqueados."""
    eventos = leer(ctx)
    sesiones = [e for e in eventos if e["tipo"] == "sesion"]
    por_fase: dict[str, float] = {}
    for s in sesiones:
        por_fase[s.get("fase", "?")] = por_fase.get(s.get("fase", "?"), 0.0) + s.get("costo_usd", 0.0)
    return {
        "sesiones": len(sesiones),
        "costo_total_usd": round(sum(s.get("costo_usd", 0.0) for s in sesiones), 4),
        "costo_por_fase": {k: round(v, 4) for k, v in por_fase.items()},
        "herramientas_usadas": sum(1 for e in eventos if e["tipo"] == "herramienta"),
        "bloqueos": [e for e in eventos if e.get("bloqueado")],
    }
