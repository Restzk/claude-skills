"""Ejecución del comando de verificación (tests, linter o build). No usa tokens.

Se usa shell=True a propósito: la verificación es una línea de shell escrita por el usuario en
kit.toml (puede tener `&&`). Como una tarea del plan puede traer su propio comando, generado por
Claude, TODO comando pasa antes por el guardián (misma lista de prohibidos que el hook).
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

from .seguridad.comandos import evaluar_comando


def verificar(comando: str, cwd: Path, timeout: float | None = 600,
              extra: list[str] | tuple[str, ...] = ()) -> tuple[bool, str]:
    """Corre `comando` en `cwd`. Devuelve (pasó, salida combinada).

    OJO: ejecuta código escrito por Claude (los tests). Para máxima seguridad corre el kit dentro
    de un contenedor o máquina virtual sin credenciales (ver README, "Limitaciones").
    """
    razon = evaluar_comando(comando, Path(cwd), extra=extra)
    if razon:
        return False, f"Comando de verificación bloqueado por el kit de seguridad: {razon}"
    if timeout is not None and not math.isfinite(timeout):
        timeout = None
    try:
        r = subprocess.run(comando, shell=True, cwd=cwd, capture_output=True, text=True,  # noqa: S602
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, f"La verificación superó el tiempo máximo ({timeout:.0f}s): {comando}"
    return r.returncode == 0, (r.stdout + "\n" + r.stderr).strip()


def cola(texto: str, max_caracteres: int) -> str:
    """Últimos caracteres de una salida: ahí suele estar el error y así se ahorran tokens."""
    return texto if len(texto) <= max_caracteres else "…" + texto[-max_caracteres:]
