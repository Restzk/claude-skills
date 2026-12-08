"""Hook PreToolUse de Claude Code: el guardián que corre ANTES de cada herramienta.

Claude Code le pasa por stdin un JSON con `tool_name`, `tool_input` y `cwd`.
Si la acción está prohibida, sale con código 2 y el motivo en stderr: Claude Code la bloquea
y le muestra el motivo a Claude. Todo se registra en la auditoría (punto 9).

Uso: python -m kitclaude.nucleo.seguridad.hook   (lo configura el kit automáticamente)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from kitclaude.nucleo.auditoria import registrar_en
from kitclaude.nucleo.seguridad.comandos import evaluar_comando, verificar_ruta

_ARCHIVOS_LECTURA = {"Read", "Grep", "Glob"}
_ARCHIVOS_ESCRITURA = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def decidir(datos: dict, proyecto: Path, extra: list[str]) -> tuple[str, str | None]:
    """Devuelve (detalle, razón_de_bloqueo_o_None)."""
    herramienta = datos.get("tool_name", "")
    entrada = datos.get("tool_input") or {}
    cwd = Path(datos.get("cwd") or proyecto)
    if herramienta == "Bash":
        comando = entrada.get("command", "")
        return comando, evaluar_comando(comando, proyecto, cwd, extra)
    if herramienta in _ARCHIVOS_ESCRITURA | _ARCHIVOS_LECTURA:
        ruta = entrada.get("file_path") or entrada.get("notebook_path") or entrada.get("path")
        return str(ruta or ""), verificar_ruta(ruta, proyecto, herramienta in _ARCHIVOS_ESCRITURA)
    if herramienta == "WebFetch":
        return entrada.get("url", ""), None
    return json.dumps(entrada)[:200], None


def main() -> int:
    try:
        datos = json.load(sys.stdin)
    except json.JSONDecodeError:
        print("Bloqueado por el kit: entrada del hook ilegible", file=sys.stderr)
        return 2
    proyecto = Path(os.environ.get("KIT_PROYECTO") or datos.get("cwd") or ".").resolve()
    extra = json.loads(os.environ.get("KIT_PROHIBIDOS") or "[]")
    detalle, razon = decidir(datos, proyecto, extra)

    raiz = os.environ.get("KIT_RAIZ")
    if raiz:
        registrar_en(Path(raiz) / ".kit" / "auditoria.jsonl", "herramienta",
                     sesion=os.environ.get("KIT_SESION", "?"), herramienta=datos.get("tool_name"),
                     detalle=detalle[:300], bloqueado=razon)
    if razon:
        print(f"Bloqueado por el kit de seguridad: {razon}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
