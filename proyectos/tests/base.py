"""Utilidades de prueba: repositorio git temporal + Claude simulado."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from kitclaude.nucleo.config import Contexto

FALSO = Path(__file__).resolve().parent / "claude_falso.py"

VERIFICADOR = '''import pathlib, sys
p = pathlib.Path("hola.txt")
sys.exit(0 if p.exists() and p.read_text().strip() == "ok" else print("AssertionError: hola.txt no dice ok") or 1)
'''


class PruebaConRepo(unittest.TestCase):
    """Cada prueba corre en un repo git nuevo con kit.toml apuntando al Claude simulado."""

    config_extra = ""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="kit-prueba-")).resolve()
        self.raiz = self.dir / "proyecto"
        self.raiz.mkdir()
        self.guion = self.dir / "guion.json"
        self.guion.write_text("[]", encoding="utf-8")
        self._git("init", "-q", "-b", "main")
        self._git("config", "user.email", "kit@ejemplo.invalid")
        self._git("config", "user.name", "Kit Pruebas")
        self._git("config", "commit.gpgsign", "false")
        (self.raiz / "verificar.py").write_text(VERIFICADOR, encoding="utf-8")
        comando = json.dumps([sys.executable, str(FALSO)])
        verif = json.dumps(f'"{sys.executable}" verificar.py')
        (self.raiz / "kit.toml").write_text(
            f"[claude]\ncomando = {comando}\n"
            f"[andamiaje]\nverificacion = {verif}\nusar_investigacion = false\n"
            f"[investigacion]\nusar_claude = false\n"
            f"[seguridad]\nescaner_obligatorio = false\n" + self.config_extra,
            encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "inicio")
        self.ctx = Contexto.crear(self.raiz)
        self._env = {"KIT_FALSO_GUION": str(self.guion), "KIT_SELLOS": str(self.dir / "sellos")}
        import os
        self._env_previo = {k: os.environ.get(k) for k in self._env}
        os.environ.update(self._env)

    def tearDown(self):
        import os
        for k, v in self._env_previo.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        # Quitar worktrees antes de borrar (Windows bloquea archivos abiertos).
        subprocess.run(["git", "worktree", "prune"], cwd=self.raiz, capture_output=True)
        shutil.rmtree(self.dir, ignore_errors=True)

    def _git(self, *args) -> str:
        return subprocess.run(["git", *args], cwd=self.raiz, capture_output=True, text=True,
                              check=True).stdout

    def poner_guion(self, pasos: list[dict]):
        self.guion.write_text(json.dumps(pasos), encoding="utf-8")
        for sufijo in (".usados", ".log"):
            Path(str(self.guion) + sufijo).unlink(missing_ok=True)

    def llamadas(self) -> list[dict]:
        log = Path(str(self.guion) + ".log")
        if not log.exists():
            return []
        return [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()]

    def commits(self) -> list[str]:
        return self._git("log", "--format=%s").splitlines()
