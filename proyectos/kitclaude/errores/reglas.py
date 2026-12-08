"""Reglas propuestas y aprobadas. NADA se aplica solo: cada regla necesita tu aprobación.

.kit/propuestas.json -> {"version": n, "propuestas": [{id, regla, razon, firma, fallos, estado, ...}]}
.kit/reglas.md       -> reglas aprobadas; se inyectan en el prompt de cada tarea.
"""
from __future__ import annotations

import json
import os
import time
from typing import Callable

from ..nucleo import aprobacion, auditoria

PENDIENTE, APROBADA, RECHAZADA = "pendiente", "aprobada", "rechazada"


def _ruta(ctx):
    return ctx.ruta("propuestas.json")


def cargar(ctx) -> dict:
    ruta = _ruta(ctx)
    if not ruta.exists():
        return {"version": 0, "propuestas": []}
    return json.loads(ruta.read_text(encoding="utf-8"))


def guardar(ctx, datos: dict) -> None:
    ruta = _ruta(ctx)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ruta)


def version(ctx) -> int:
    """Cuántas reglas se aprobaron hasta ahora (permite medir antes/después)."""
    return cargar(ctx)["version"]


def reglas_activas(ctx) -> str:
    ruta = ctx.estado / "reglas.md"
    return ruta.read_text(encoding="utf-8").strip() if ruta.exists() else ""


def agregar_propuestas(ctx, nuevas: list[dict]) -> list[dict]:
    datos = cargar(ctx)
    base = len(datos["propuestas"])
    creadas = []
    for i, p in enumerate(nuevas, start=1):
        p = {"id": f"P{base + i}", "estado": PENDIENTE, "creada": time.strftime("%Y-%m-%dT%H:%M:%S"), **p}
        datos["propuestas"].append(p)
        creadas.append(p)
    guardar(ctx, datos)
    return creadas


def listar(ctx, estado: str | None = None) -> list[dict]:
    return [p for p in cargar(ctx)["propuestas"] if estado is None or p["estado"] == estado]


def _buscar(datos: dict, id_: str) -> dict:
    for p in datos["propuestas"]:
        if p["id"].lower() == id_.lower():
            return p
    raise KeyError(f"No existe la propuesta {id_}")


def aprobar(ctx, id_: str, confirmar: Callable[[str], bool] | None = None) -> bool:
    """Muestra la regla y la aplica sólo si el usuario confirma."""
    confirmar = confirmar or aprobacion.confirmar
    datos = cargar(ctx)
    p = _buscar(datos, id_)
    if p["estado"] != PENDIENTE:
        raise ValueError(f"{p['id']} ya está {p['estado']}")
    print(f"\nPropuesta {p['id']} (patrón con {p.get('fallos', '?')} fallos)\n"
          f"  Regla: {p['regla']}\n  Razón: {p.get('razon', '')}\n  Firma: {p.get('firma', '')}")
    if not confirmar(f"¿Aplicar la regla {p['id']}?"):
        return False
    datos["version"] += 1
    p.update(estado=APROBADA, aprobada=time.strftime("%Y-%m-%dT%H:%M:%S"), version=datos["version"])
    guardar(ctx, datos)
    with open(ctx.ruta("reglas.md"), "a", encoding="utf-8") as f:
        f.write(f"- [R{datos['version']}] {p['regla']}\n")
    auditoria.registrar(ctx, "regla_aprobada", propuesta=p["id"], regla=p["regla"])
    return True


def rechazar(ctx, id_: str) -> None:
    datos = cargar(ctx)
    p = _buscar(datos, id_)
    p.update(estado=RECHAZADA, rechazada=time.strftime("%Y-%m-%dT%H:%M:%S"))
    guardar(ctx, datos)
    auditoria.registrar(ctx, "regla_rechazada", propuesta=p["id"])
