"""Escáner de secretos (punto 3): claves API, tokens y contraseñas en los cambios.

Se escanean sólo las líneas AGREGADAS del diff. Si hay hallazgos, el commit se bloquea.
Las muestras se redactan para que el secreto no termine copiado en logs ni en prompts.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

_PATRONES: list[tuple[str, re.Pattern]] = [(n, re.compile(p)) for n, p in [
    ("Clave privada", r"-----BEGIN ((RSA|EC|DSA|OPENSSH|PGP|ENCRYPTED) )?PRIVATE KEY"),
    ("Clave AWS", r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("Token GitHub", r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{50,}"),
    ("Clave Anthropic", r"\bsk-ant-[A-Za-z0-9_\-]{20,}"),
    ("Clave OpenAI", r"\bsk-(proj-)?[A-Za-z0-9]{20,}"),
    ("Token Slack", r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    ("Clave Google", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("Clave Stripe", r"\b(sk|rk)_live_[0-9a-zA-Z]{20,}"),
    ("JWT", r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    ("URL con contraseña", r"\b[a-z][a-z0-9+.-]*://[^\s:/@\"']+:[^\s:/@\"']{4,}@"),
]]

# clave = "valor" con nombres típicos de secretos (en inglés y español).
_GENERICO = re.compile(
    r"(?i)([\w.-]*(api[_-]?key|secret|token|passw(or)?d|pwd|clave|contrase(ñ|n)a|auth)[\w.-]*)"
    r"\s*[:=]\s*[\"']([^\"'\s]{8,})[\"']")
_MARCADORES = re.compile(
    r"(?i)(x{4,}|\*{3,}|<[^>]*>|\$\{|\{\{|example|ejemplo|changeme|cambiar|your[_-]|tu[_-]"
    r"|dummy|placeholder|fake|falso|redacted|\.\.\.)")


@dataclass
class Hallazgo:
    tipo: str
    archivo: str
    linea: int
    muestra: str  # redactada

    def __str__(self) -> str:
        return f"{self.archivo}:{self.linea} {self.tipo} ({self.muestra})"


def entropia(s: str) -> float:
    """Entropía de Shannon por carácter: los secretos reales suelen superar 3.0."""
    if not s:
        return 0.0
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


def _redactar(s: str) -> str:
    return s[:4] + "…" + f"[{len(s)} caracteres]"


def escanear_texto(texto: str, archivo: str = "", linea_inicial: int = 1) -> list[Hallazgo]:
    hallazgos = []
    for i, linea in enumerate(texto.splitlines(), start=linea_inicial):
        encontrado = False
        for tipo, patron in _PATRONES:
            m = patron.search(linea)
            if m and not _MARCADORES.search(m.group(0)):
                hallazgos.append(Hallazgo(tipo, archivo, i, _redactar(m.group(0))))
                encontrado = True
                break
        if encontrado:
            continue
        for m in _GENERICO.finditer(linea):
            valor = m.group(5)
            if not _MARCADORES.search(valor) and entropia(valor) >= 3.0:
                hallazgos.append(Hallazgo(f"Posible secreto en '{m.group(1)}'", archivo, i,
                                          _redactar(valor)))
    return hallazgos


def escanear_diff(diff: str) -> list[Hallazgo]:
    """Escanea sólo las líneas agregadas (+) de un diff unificado."""
    hallazgos: list[Hallazgo] = []
    archivo, linea = "", 0
    for l in diff.splitlines():
        if l.startswith("+++ "):
            archivo = l[6:] if l.startswith("+++ b/") else l[4:]
        elif l.startswith("@@"):
            m = re.search(r"\+(\d+)", l)
            linea = int(m.group(1)) if m else 0
        elif l.startswith("+"):
            hallazgos += escanear_texto(l[1:], archivo, linea)
            linea += 1
    return hallazgos
