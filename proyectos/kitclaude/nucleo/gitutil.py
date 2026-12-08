"""Operaciones de git usadas por los sistemas: puntos de control, diffs y worktrees.

`.kit/` siempre queda fuera de los commits (ver config._excluir_de_git).
"""
from __future__ import annotations

import subprocess
from pathlib import Path


class ErrorGit(Exception):
    pass


def git(raiz: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=raiz, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise ErrorGit(f"git {' '.join(args)} falló: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout


def es_repo(raiz: Path) -> bool:
    return git(raiz, "rev-parse", "--is-inside-work-tree", check=False).strip() == "true"


def head(raiz: Path) -> str:
    return git(raiz, "rev-parse", "HEAD").strip()


def preparar(raiz: Path) -> None:
    """git add -A. El estado del kit (.kit/) ya está en info/exclude, así que no se agrega."""
    git(raiz, "add", "-A")


def diff_preparado(raiz: Path, base: str) -> str:
    preparar(raiz)
    return git(raiz, "diff", "--cached", "-U0", base)


def archivos_cambiados(raiz: Path, base: str) -> list[str]:
    """Archivos agregados o modificados (no borrados) respecto de `base`."""
    preparar(raiz)
    salida = git(raiz, "diff", "--cached", "--name-only", "--diff-filter=ACMR", base)
    return [l for l in salida.splitlines() if l.strip()]


def estadisticas(raiz: Path, base: str) -> tuple[int, int]:
    """(archivos tocados, líneas agregadas + borradas) respecto de `base`."""
    preparar(raiz)
    archivos = lineas = 0
    for l in git(raiz, "diff", "--cached", "--numstat", base).splitlines():
        partes = l.split("\t")
        if len(partes) >= 3:
            archivos += 1
            lineas += sum(int(x) for x in partes[:2] if x.isdigit())
    return archivos, lineas


def commit(raiz: Path, mensaje: str) -> str | None:
    """Crea el commit de punto de control. Devuelve el sha o None si no había cambios."""
    preparar(raiz)
    if not git(raiz, "diff", "--cached", "--name-only").strip():
        return None
    git(raiz, "commit", "-q", "-m", mensaje)
    return head(raiz)


def guardar_descarte(raiz: Path, base: str, destino: Path) -> Path:
    """Guarda los cambios que se van a descartar como .patch (se pueden recuperar)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    preparar(raiz)
    destino.write_text(git(raiz, "diff", "--cached", "--binary", base), encoding="utf-8")
    return destino


def volver_a(raiz: Path, ref: str) -> None:
    """Vuelve al punto de control: descarta cambios y archivos nuevos dentro del proyecto.

    `git clean` no usa -x, así que respeta lo ignorado (incluido .kit/).
    """
    git(raiz, "reset", "-q", "--hard", ref)
    git(raiz, "clean", "-q", "-fd")


def log_reciente(raiz: Path, n: int = 8) -> str:
    return git(raiz, "log", f"-n{n}", "--oneline", "--no-decorate", check=False).strip()


def worktree_agregar(raiz: Path, ruta: Path, rama: str, base: str) -> None:
    git(raiz, "worktree", "add", "-q", "-b", rama, str(ruta), base)


def worktree_quitar(raiz: Path, ruta: Path, rama: str | None = None) -> None:
    git(raiz, "worktree", "remove", "--force", str(ruta), check=False)
    if rama:
        git(raiz, "branch", "-D", rama, check=False)
    git(raiz, "worktree", "prune", check=False)


def mostrar_archivo(raiz: Path, ref: str, ruta_rel: str) -> str | None:
    """Contenido de un archivo en un commit, o None si no existía."""
    r = subprocess.run(["git", "show", f"{ref}:{ruta_rel}"], cwd=raiz, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else None
