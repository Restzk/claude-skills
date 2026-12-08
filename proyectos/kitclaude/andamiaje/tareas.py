"""Estado de las tareas guardado FUERA de la conversación, para retomar donde quedó.

.kit/tareas.json  -> lista de tareas con su estado (pendiente, en_curso, hecha, bloqueada, detenida)
.kit/progreso.md  -> notas de progreso legibles; las últimas se pasan a cada sesión nueva.
"""
from __future__ import annotations

import json
import os
import time

PENDIENTE, EN_CURSO, HECHA, BLOQUEADA, DETENIDA = "pendiente", "en_curso", "hecha", "bloqueada", "detenida"


def cargar(ctx) -> dict:
    ruta = ctx.estado / "tareas.json"
    if not ruta.exists():
        return {"spec": "", "tareas": []}
    return json.loads(ruta.read_text(encoding="utf-8"))


def guardar(ctx, estado: dict) -> None:
    """Escritura atómica: si el proceso se corta, el archivo anterior queda intacto."""
    ruta = ctx.ruta("tareas.json")
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(estado, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ruta)


def anotar_progreso(ctx, texto: str) -> None:
    with open(ctx.ruta("progreso.md"), "a", encoding="utf-8") as f:
        f.write(f"- {time.strftime('%Y-%m-%d %H:%M')} {texto.strip()}\n")


def ultimas_notas(ctx, n: int = 5) -> str:
    """Sólo las últimas n notas: suficiente para orientarse sin gastar tokens de más."""
    ruta = ctx.estado / "progreso.md"
    if not ruta.exists():
        return ""
    return "\n".join(ruta.read_text(encoding="utf-8").splitlines()[-n:])


def resumen(estado: dict) -> dict[str, int]:
    conteo: dict[str, int] = {}
    for t in estado["tareas"]:
        conteo[t["estado"]] = conteo.get(t["estado"], 0) + 1
    return conteo
