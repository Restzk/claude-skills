"""Análisis estático de vulnerabilidades (punto 4) sobre los archivos nuevos o modificados.

Usa Semgrep si está instalado (muchos lenguajes) y si no, Bandit (Python).
Bloquea hallazgos graves: severidad ERROR en Semgrep, HIGH en Bandit.
Si no hay escáner y `escaner_obligatorio = true`, bloquea: fallar cerrado es lo seguro.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

EXTENSIONES_CODIGO = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".java", ".rb",
                      ".php", ".cs", ".rs", ".c", ".cc", ".cpp", ".h", ".kt", ".swift", ".sh",
                      ".ps1", ".scala", ".tf", ".yaml", ".yml", ".dockerfile"}


@dataclass
class ResultadoEstatico:
    ok: bool
    herramienta: str = ""
    hallazgos: list[str] = field(default_factory=list)  # bloquean
    avisos: list[str] = field(default_factory=list)     # no bloquean


def _bandit() -> list[str] | None:
    if importlib.util.find_spec("bandit"):
        return [sys.executable, "-m", "bandit"]
    ruta = shutil.which("bandit")
    return [ruta] if ruta else None


def _semgrep(ctx, raiz: Path, archivos: list[str]) -> ResultadoEstatico:
    config = ctx.cfg["seguridad"].get("semgrep_config", "p/default")
    r = subprocess.run([shutil.which("semgrep"), "scan", "--config", config, "--json", "--quiet",
                        "--metrics", "off", *archivos], cwd=raiz, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    try:
        datos = json.loads(r.stdout)
    except json.JSONDecodeError:
        return ResultadoEstatico(False, "semgrep", [f"Semgrep falló: {r.stderr.strip()[-300:]}"])
    res = ResultadoEstatico(True, "semgrep")
    for h in datos.get("results", []):
        texto = f"{h['path']}:{h['start']['line']} {h['check_id']}"
        if h.get("extra", {}).get("severity") == "ERROR":
            res.hallazgos.append(texto)
        else:
            res.avisos.append(texto)
    res.ok = not res.hallazgos
    return res


def _bandit_scan(cmd: list[str], raiz: Path, archivos: list[str]) -> ResultadoEstatico:
    r = subprocess.run(cmd + ["-q", "-f", "json", *archivos], cwd=raiz, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=600)
    try:
        datos = json.loads(r.stdout)
    except json.JSONDecodeError:
        return ResultadoEstatico(False, "bandit", [f"Bandit falló: {r.stderr.strip()[-300:]}"])
    res = ResultadoEstatico(True, "bandit")
    for h in datos.get("results", []):
        texto = f"{h['filename']}:{h['line_number']} {h['test_id']} {h['issue_text']}"
        if h.get("issue_severity") == "HIGH":
            res.hallazgos.append(texto)
        elif h.get("issue_severity") == "MEDIUM":
            res.avisos.append(texto)
    res.ok = not res.hallazgos
    return res


def analizar(ctx, raiz: Path, archivos: list[str]) -> ResultadoEstatico:
    # Prefijo ./ : un archivo llamado "--config=..." no puede inyectarse como opción del escáner.
    archivos = [a if a.startswith("./") else "./" + a for a in archivos]
    codigo = [a for a in archivos if Path(a).suffix.lower() in EXTENSIONES_CODIGO
              or Path(a).name.lower() == "dockerfile"]
    if not codigo:
        return ResultadoEstatico(True, "ninguno", avisos=["sin archivos de código nuevos"])
    obligatorio = ctx.cfg["seguridad"].get("escaner_obligatorio", True)

    if shutil.which("semgrep"):
        return _semgrep(ctx, raiz, codigo)

    bandit = _bandit()
    python = [a for a in codigo if a.endswith(".py")]
    otros = [a for a in codigo if not a.endswith(".py")]
    if bandit and python:
        res = _bandit_scan(bandit, raiz, python)
        if otros:
            msg = f"sin escáner para: {', '.join(otros[:5])} (instala Semgrep)"
            (res.hallazgos if obligatorio else res.avisos).append(msg)
            res.ok = not res.hallazgos
        return res

    msg = "No hay escáner estático instalado (instala Semgrep, o Bandit con `pip install bandit`)."
    if obligatorio:
        return ResultadoEstatico(False, "ninguno", [msg + " Bloqueado porque escaner_obligatorio = true."])
    return ResultadoEstatico(True, "ninguno", avisos=[msg])
