"""Estado de las tareas guardado FUERA de la conversación, para retomar donde quedó.

.kit/tareas.json  -> lista de tareas con su estado (pendiente, en_curso, hecha, bloqueada, detenida)
.kit/progreso.md  -> notas de progreso legibles; las últimas se pasan a cada sesión nueva.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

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


_CAMPOS_SELLADOS = ("id", "titulo", "descripcion", "criterio", "verificacion")


def _huella(estado: dict) -> str:
    """Huella de todo lo que llega al prompt o se ejecuta: tareas, criterios y comandos."""
    datos = [[t.get(c) for c in _CAMPOS_SELLADOS] for t in estado["tareas"]]
    return hashlib.sha256(json.dumps(datos, ensure_ascii=False).encode()).hexdigest()


def aprobar_verificaciones(ctx, estado: dict) -> None:
    """Activa los comandos de verificación propuestos por Claude (sólo tras la aprobación del usuario)."""
    for t in estado["tareas"]:
        if t.get("verificacion_propuesta"):
            t["verificacion"] = t["verificacion_propuesta"]
    guardar(ctx, estado)
    sellar(ctx, estado)


def _ruta_sello(ctx) -> Path:
    """El sello vive FUERA del proyecto (~/.kitclaude/sellos).

    Las herramientas de archivos de Claude no pueden escribir fuera del proyecto y el guardián
    bloquea los comandos que mencionan .kitclaude. No es una garantía absoluta (Bash puede
    ejecutar código arbitrario): para eso, corre el kit en un contenedor (ver README).
    """
    carpeta = Path(os.environ.get("KIT_SELLOS") or Path.home() / ".kitclaude" / "sellos")
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta / (hashlib.sha256(str(ctx.raiz).encode()).hexdigest()[:20] + ".sha256")


def sellar(ctx, estado: dict) -> None:
    """Se llama cuando el usuario crea o aprueba el plan."""
    _ruta_sello(ctx).write_text(_huella(estado), encoding="utf-8")


def sello_valido(ctx, estado: dict) -> bool:
    """False si alguien cambió las tareas o sus comandos de verificación después de aprobarlas."""
    ruta = _ruta_sello(ctx)
    return ruta.exists() and ruta.read_text(encoding="utf-8").strip() == _huella(estado)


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
