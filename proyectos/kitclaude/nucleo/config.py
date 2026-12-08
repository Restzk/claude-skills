"""Configuración y contexto compartido por todos los sistemas del kit."""
from __future__ import annotations

import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

# kit.toml empaquetado con los valores seguros por defecto.
RUTA_DEFECTO = Path(__file__).resolve().parent.parent / "kit.toml"


def _mezclar(base: dict, extra: dict) -> dict:
    """Mezcla recursiva: lo que define el proyecto pisa a los valores por defecto."""
    for clave, valor in extra.items():
        if isinstance(valor, dict) and isinstance(base.get(clave), dict):
            _mezclar(base[clave], valor)
        else:
            base[clave] = valor
    return base


def cargar_config(raiz: Path) -> dict:
    with open(RUTA_DEFECTO, "rb") as f:
        cfg = tomllib.load(f)
    propio = raiz / "kit.toml"
    if propio.exists():
        with open(propio, "rb") as f:
            _mezclar(cfg, tomllib.load(f))
    return cfg


def encontrar_raiz(desde: Path | None = None) -> Path:
    """Raíz del repositorio git que contiene `desde` (o `desde` si no es un repo)."""
    desde = Path(desde or Path.cwd()).resolve()
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=desde,
                           capture_output=True, text=True, check=True)
        return Path(r.stdout.strip()).resolve()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return desde


def _excluir_de_git(raiz: Path) -> None:
    """Agrega `.kit/` a .git/info/exclude para que el estado del kit nunca se commitee.

    Se usa info/exclude (local) en vez de .gitignore para no tocar archivos del proyecto.
    """
    try:
        r = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=raiz,
                           capture_output=True, text=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return
    comun = Path(r.stdout.strip())
    if not comun.is_absolute():
        comun = raiz / comun
    exclude = comun / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    actual = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if ".kit/" not in actual.splitlines():
        with open(exclude, "a", encoding="utf-8") as f:
            f.write(("\n" if actual and not actual.endswith("\n") else "") + ".kit/\n")


@dataclass
class Contexto:
    """Todo lo que un sistema necesita: raíz del proyecto y configuración."""
    raiz: Path
    cfg: dict

    @classmethod
    def crear(cls, raiz: Path | None = None) -> "Contexto":
        raiz = encontrar_raiz(raiz)
        ctx = cls(raiz=raiz, cfg=cargar_config(raiz))
        ctx.estado.mkdir(exist_ok=True)
        _excluir_de_git(raiz)
        return ctx

    @property
    def estado(self) -> Path:
        """Carpeta donde el kit guarda su estado, fuera de la conversación con Claude."""
        return self.raiz / ".kit"

    def ruta(self, *partes: str) -> Path:
        p = self.estado.joinpath(*partes)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
