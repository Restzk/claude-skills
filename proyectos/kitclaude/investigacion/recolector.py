"""Recolección local de contexto: no usa tokens y no modifica nada.

- Archivos relacionados: puntaje por palabras clave de la tarea en el nombre y el contenido.
- Cambios recientes: `git log`.
- Librerías: versiones declaradas en los manifiestos y, para Python, la versión instalada.
"""
from __future__ import annotations

import re
import subprocess
from collections import Counter
from importlib import metadata
from pathlib import Path

from ..nucleo import gitutil
from ..nucleo.seguridad import dependencias
from ..nucleo.seguridad.comandos import verificar_ruta

_VACIAS = set("""
para como cada debe esta este estos estas desde hasta sobre entre cuando donde porque pero
tambien también todo todos tarea tareas archivo archivos función funcion usar crear agregar
hacer que con los las del una uno unos unas por sin sus ser hay más mas
with that this from into should must have will when where then else they them their the and
for are add use make create file files function test tests return value
""".split())
_BINARIOS = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".gz", ".exe", ".dll",
             ".so", ".pyc", ".woff", ".woff2", ".ttf", ".mp4", ".mp3", ".lock", ".bin"}
MAX_BYTES = 200_000


def palabras_clave(texto: str, maximo: int = 12) -> list[str]:
    palabras = [p.lower() for p in re.findall(r"[A-Za-z_áéíóúñ][\wáéíóúñ]{3,}", texto)]
    conteo = Counter(p for p in palabras if p not in _VACIAS)
    return [p for p, _ in conteo.most_common(maximo)]


def listar_archivos(raiz: Path) -> list[str]:
    salida = gitutil.git(raiz, "ls-files", "-co", "--exclude-standard", check=False)
    if salida.strip():
        return [l for l in salida.splitlines() if l.strip()]
    return [str(p.relative_to(raiz)).replace("\\", "/") for p in raiz.rglob("*")
            if p.is_file() and ".git" not in p.parts and ".kit" not in p.parts][:5000]


def archivos_relacionados(raiz: Path, claves: list[str], maximo: int) -> list[dict]:
    resultados = []
    for rel in listar_archivos(raiz):
        ruta = raiz / rel
        # Nunca se leen secretos (.env, ~/.ssh): misma regla que el guardián.
        if Path(rel).suffix.lower() in _BINARIOS or verificar_ruta(str(ruta), raiz, False):
            continue
        try:
            if ruta.stat().st_size > MAX_BYTES:
                continue
            texto = ruta.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        nombre, bajo = rel.lower(), texto.lower()
        puntaje = sum(3 for k in claves if k in nombre) + sum(min(bajo.count(k), 5) for k in claves)
        if puntaje == 0:
            continue
        fragmentos = []
        for n, linea in enumerate(texto.splitlines(), start=1):
            if any(k in linea.lower() for k in claves):
                fragmentos.append(f"L{n}: {linea.strip()[:140]}")
                if len(fragmentos) == 2:
                    break
        resultados.append({"ruta": rel, "puntaje": puntaje, "fragmentos": fragmentos})
    resultados.sort(key=lambda r: -r["puntaje"])
    return resultados[:maximo]


def versiones(raiz: Path) -> list[str]:
    nombres = [p.name for p in raiz.glob("requirements*.txt")]
    nombres += [n for n in ("pyproject.toml", "package.json") if (raiz / n).exists()]
    deps = dependencias.leer({n: (raiz / n).read_text(encoding="utf-8", errors="ignore") for n in nombres})
    lineas = []
    for nombre, spec in sorted(deps["python"].items()):
        try:
            instalada = f" (instalada {metadata.version(nombre)})"
        except metadata.PackageNotFoundError:
            instalada = ""
        lineas.append(f"python {nombre}{spec}{instalada}")
    lineas += [f"npm {n}@{v}" for n, v in sorted(deps["npm"].items())]
    return lineas


def recolectar(ctx, tarea: str, raiz: Path | None = None) -> dict:
    raiz = Path(raiz or ctx.raiz)
    claves = palabras_clave(tarea)
    return {
        "claves": claves,
        "archivos": archivos_relacionados(raiz, claves, ctx.cfg["investigacion"]["max_archivos"]),
        "cambios": gitutil.log_reciente(raiz, 8),
        "versiones": versiones(raiz),
    }


def formatear(datos: dict) -> str:
    """Texto compacto del contexto local (lo que se le pasa a Claude)."""
    partes = ["Archivos relacionados (ruta, puntaje, fragmentos):"]
    for a in datos["archivos"]:
        partes.append(f"- {a['ruta']} ({a['puntaje']})" + "".join(f"\n    {f}" for f in a["fragmentos"]))
    if not datos["archivos"]:
        partes.append("- (ninguno encontrado)")
    partes += ["Commits recientes:", datos["cambios"] or "(sin historial)"]
    partes += ["Librerías:"] + ([f"- {v}" for v in datos["versiones"]] or ["- (sin manifiestos)"])
    return "\n".join(partes)
