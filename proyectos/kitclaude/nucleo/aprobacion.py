"""Aprobación humana (punto 7): nada irreversible sin una confirmación explícita.

Si no hay una terminal interactiva (por ejemplo en CI), la respuesta es siempre NO.
"""
from __future__ import annotations

import sys


def confirmar(pregunta: str) -> bool:
    if not sys.stdin or not sys.stdin.isatty():
        print(f"{pregunta} -> sin terminal interactiva: se asume NO.")
        return False
    respuesta = input(f"{pregunta} [s/N]: ").strip().lower()
    return respuesta in ("s", "si", "sí", "y", "yes")
