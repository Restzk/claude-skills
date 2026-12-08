"""Auditoría de dependencias nuevas (punto 5).

1. Detecta los paquetes que Claude agregó comparando los manifiestos con el punto de control.
2. Typosquatting: nombres sospechosamente parecidos a paquetes populares (ej. `reqeusts`).
3. Vulnerabilidades conocidas: pip-audit (Python) y npm audit (Node), si están instalados.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .. import gitutil

POPULARES = {
    "python": {
        "requests", "numpy", "pandas", "django", "flask", "fastapi", "urllib3", "setuptools",
        "boto3", "botocore", "pyyaml", "cryptography", "pillow", "scipy", "matplotlib",
        "sqlalchemy", "pytest", "jinja2", "click", "beautifulsoup4", "selenium", "scrapy",
        "tensorflow", "torch", "keras", "scikit-learn", "pydantic", "httpx", "aiohttp", "openai",
        "anthropic", "colorama", "python-dateutil", "six", "certifi", "idna", "attrs",
        "packaging", "wheel", "pip", "rich", "typer", "uvicorn", "gunicorn", "celery", "redis",
        "psycopg2", "pymongo", "lxml", "paramiko", "docker", "transformers", "python-dotenv",
        "bandit", "semgrep", "pip-audit", "tqdm", "pyjwt", "markdown", "openpyxl",
    },
    "npm": {
        "react", "react-dom", "express", "lodash", "axios", "vue", "next", "typescript",
        "webpack", "@babel/core", "jquery", "moment", "chalk", "commander", "debug", "dotenv",
        "eslint", "prettier", "jest", "mocha", "request", "uuid", "yargs", "body-parser", "cors",
        "mongoose", "socket.io", "redux", "tailwindcss", "vite", "rxjs", "underscore", "async",
        "bluebird", "classnames", "cross-env", "nodemon", "ws", "node-fetch", "inquirer",
        "minimist", "glob", "fs-extra", "zod", "electron", "coffee-script", "colors", "dayjs",
    },
}


@dataclass
class ResultadoDependencias:
    ok: bool = True
    nuevas: list[tuple[str, str]] = field(default_factory=list)
    hallazgos: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


def normalizar(nombre: str, eco: str) -> str:
    n = nombre.strip().lower()
    return re.sub(r"[._]+", "-", n) if eco == "python" else n


def distancia(a: str, b: str) -> int:
    """Distancia de Levenshtein (ediciones mínimas entre dos cadenas)."""
    previa = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        actual = [i]
        for j, cb in enumerate(b, 1):
            actual.append(min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + (ca != cb)))
        previa = actual
    return previa[-1]


def sospechoso(nombre: str, eco: str) -> str | None:
    """Motivo si el nombre parece una imitación de un paquete popular, o None."""
    n = normalizar(nombre, eco)
    populares = POPULARES.get(eco, set())
    if n in populares:
        return None
    sin_sep = re.sub(r"[-_.]", "", n)
    for p in populares:
        if sin_sep == re.sub(r"[-_.]", "", p):
            return f"'{nombre}' se parece a '{p}' (sólo cambia un separador)"
        d = distancia(n, p)
        if d == 1 or (d == 2 and len(p) >= 7):
            return f"'{nombre}' se parece a '{p}' (posible typosquatting)"
    return None


def _de_requirements(texto: str) -> dict[str, str]:
    deps = {}
    for linea in texto.splitlines():
        linea = linea.split("#")[0].strip()
        if not linea:
            continue
        # Opciones de pip (--index-url, -e git+..., -r otro.txt) y líneas ilegibles NO se ignoran:
        # se registran con una especificación inválida para que, si son nuevas, bloqueen.
        if linea.startswith("-"):
            deps[f"<opción {linea[:60]}>"] = "@opcion"
            continue
        m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)(\[.*?\])?(.*)", linea)
        if m:
            deps[normalizar(m.group(1), "python")] = m.group(3).split(";")[0].strip()
        else:
            deps[f"<línea {linea[:60]}>"] = "@ilegible"
    return deps


def _de_pyproject(texto: str) -> dict[str, str]:
    try:
        datos = tomllib.loads(texto)
    except tomllib.TOMLDecodeError:
        return {}
    lista = list(datos.get("project", {}).get("dependencies", []))
    for extra in datos.get("project", {}).get("optional-dependencies", {}).values():
        lista += extra
    deps = _de_requirements("\n".join(lista))
    for n, v in datos.get("tool", {}).get("poetry", {}).get("dependencies", {}).items():
        if n.lower() == "python":
            continue
        if isinstance(v, dict):
            # {git = ..., url = ..., path = ...} trae código de fuera del índice: no estándar.
            fuente = next((k for k in ("git", "url", "path", "file", "source") if k in v), None)
            v = f"@{fuente}" if fuente else str(v.get("version", ""))
        deps[normalizar(n, "python")] = v if isinstance(v, str) else "@ilegible"
    return deps


def _de_package_json(texto: str) -> dict[str, str]:
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError:
        return {}
    deps = {}
    for clave in ("dependencies", "devDependencies", "optionalDependencies"):
        deps.update({n.lower(): str(v) for n, v in (datos.get(clave) or {}).items()})
    return deps


def _manifiestos(raiz: Path) -> list[str]:
    nombres = [p.name for p in raiz.glob("requirements*.txt")]
    return nombres + [n for n in ("pyproject.toml", "package.json") if (raiz / n).exists()]


def leer(textos: dict[str, str | None]) -> dict[str, dict[str, str]]:
    """{'python': {nombre: versión}, 'npm': {...}} a partir de {archivo: contenido}."""
    res: dict[str, dict[str, str]] = {"python": {}, "npm": {}}
    for nombre, texto in textos.items():
        if not texto:
            continue
        if nombre.startswith("requirements"):
            res["python"].update(_de_requirements(texto))
        elif nombre == "pyproject.toml":
            res["python"].update(_de_pyproject(texto))
        elif nombre == "package.json":
            res["npm"].update(_de_package_json(texto))
    return res


_SPEC_VALIDA = re.compile(r"((~=|==|!=|<=|>=|<|>|===)[\w.*+!-]+)?(,(~=|==|!=|<=|>=|<|>|===)[\w.*+!-]+)*")


def _pip_audit() -> list[str] | None:
    if importlib.util.find_spec("pip_audit"):
        return [sys.executable, "-m", "pip_audit"]
    ruta = shutil.which("pip-audit")
    return [ruta] if ruta else None


def _auditar_python(ctx, nuevas: dict[str, str], res: ResultadoDependencias, obligatorio: bool):
    # Sólo especificadores estándar (sin URLs, rutas ni opciones de pip) son aceptables; se revisa
    # siempre, haya o no pip-audit instalado.
    raros = [n + v for n, v in nuevas.items() if not _SPEC_VALIDA.fullmatch(v.replace(" ", ""))]
    if raros:
        res.hallazgos.append(f"dependencias con especificación no estándar (URL u opciones): {', '.join(raros)[:200]}")
        nuevas = {n: v for n, v in nuevas.items() if n + v not in raros}
        if not nuevas:
            return
    cmd = _pip_audit()
    if not cmd:
        msg = "pip-audit no está instalado: no se pudieron revisar vulnerabilidades de paquetes Python nuevos"
        (res.hallazgos if obligatorio else res.avisos).append(msg)
        return
    req = ctx.ruta("tmp", "requirements-nuevas.txt")
    req.write_text("\n".join(n + v for n, v in nuevas.items()), encoding="utf-8")
    r = subprocess.run(cmd + ["-r", str(req), "-f", "json", "--progress-spinner", "off"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    try:
        datos = json.loads(r.stdout)
    except json.JSONDecodeError:
        msg = f"pip-audit falló: {r.stderr.strip()[-300:]}"
        (res.hallazgos if obligatorio else res.avisos).append(msg)
        return
    deps = datos.get("dependencies", datos) if isinstance(datos, dict) else datos
    for d in deps:
        for v in d.get("vulns", []):
            res.hallazgos.append(f"{d['name']} {d.get('version', '')}: vulnerabilidad {v.get('id')}")


def _auditar_npm(raiz: Path, res: ResultadoDependencias, obligatorio: bool):
    npm = shutil.which("npm")
    if not npm or not (raiz / "package-lock.json").exists():
        msg = "npm audit no disponible (falta npm o package-lock.json)"
        (res.hallazgos if obligatorio else res.avisos).append(msg)
        return
    r = subprocess.run([npm, "audit", "--json"], cwd=raiz, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    try:
        vul = json.loads(r.stdout).get("metadata", {}).get("vulnerabilities", {})
    except json.JSONDecodeError:
        (res.hallazgos if obligatorio else res.avisos).append("npm audit falló")
        return
    graves = vul.get("high", 0) + vul.get("critical", 0)
    if graves:
        res.hallazgos.append(f"npm audit: {graves} vulnerabilidades altas o críticas")


def auditar(ctx, raiz: Path, base: str) -> ResultadoDependencias:
    obligatorio = ctx.cfg["seguridad"].get("escaner_obligatorio", True)
    nombres = _manifiestos(raiz)
    antes = leer({n: gitutil.mostrar_archivo(raiz, base, n) for n in nombres})
    despues = leer({n: (raiz / n).read_text(encoding="utf-8", errors="replace") for n in nombres})

    res = ResultadoDependencias()
    for eco in ("python", "npm"):
        nuevas = {n: v for n, v in despues[eco].items() if n not in antes[eco]}
        if not nuevas:
            continue
        res.nuevas += [(eco, n) for n in nuevas]
        for n in nuevas:
            motivo = sospechoso(n, eco)
            if motivo:
                res.hallazgos.append(motivo)
        if eco == "python":
            _auditar_python(ctx, nuevas, res, obligatorio)
        else:
            # git+, file:, http(s):, github:, link:, npm:alias o usuario/repo: fuera del registro.
            raras = [f"{n}@{v}" for n, v in nuevas.items() if ":" in v or "/" in v]
            if raras:
                res.hallazgos.append(f"dependencias npm fuera del registro: {', '.join(raras)[:200]}")
            _auditar_npm(raiz, res, obligatorio)
    res.ok = not res.hallazgos
    return res
