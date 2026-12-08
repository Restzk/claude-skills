"""Ejecutor de Claude Code en modo no interactivo (`claude -p`).

- Cada llamada es una sesión NUEVA: el contexto nunca se ensucia entre tareas.
- Permisos mínimos (punto 1): cada fase recibe sólo las herramientas que necesita.
  La investigación es de solo lectura; el plan, el análisis y el juez no tienen herramientas.
- Guardián (punto 2): se instala un hook PreToolUse que bloquea comandos peligrosos.
- Límites (punto 8): --max-budget-usd y un timeout según el presupuesto restante.
- Auditoría (punto 9): cada sesión queda registrada con su costo y duración.

Ahorro de tokens:
- `--tools` carga sólo las definiciones de las herramientas de la fase (menos tokens de sistema).
- `--strict-mcp-config` evita cargar servidores MCP que la tarea no usa.
- Las fases que no escriben código usan el modelo barato.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import auditoria
from .presupuesto import LimiteExcedido, Presupuesto
from .seguridad.inyeccion import PREAMBULO

# Herramientas por fase: lo mínimo indispensable.
HERRAMIENTAS_FASE: dict[str, list[str]] = {
    "plan": [],
    "investigacion": ["Read", "Grep", "Glob"],
    "codigo": ["Read", "Edit", "Write", "Glob", "Grep", "Bash"],
    "analisis": [],
    "juez": [],
}
HERRAMIENTAS_WEB = ["WebFetch", "WebSearch"]
FASES_BARATAS = {"investigacion", "analisis", "juez"}

# Defensa en profundidad: además del hook, reglas de denegación nativas de Claude Code.
REGLAS_DENEGAR = [
    "Read(~/.ssh/**)", "Edit(~/.ssh/**)", "Read(**/.env)", "Edit(**/.env)", "Write(**/.env)",
    "Read(**/.env.*)", "Bash(git push:*)", "Bash(sudo:*)", "Bash(git merge:*)",
]


@dataclass
class Respuesta:
    texto: str
    costo_usd: float
    segundos: float
    ok: bool
    sesion: str | None = None
    error: str = ""


def herramientas_para(ctx, fase: str) -> list[str]:
    herramientas = list(HERRAMIENTAS_FASE[fase])
    if fase == "investigacion" and ctx.cfg["investigacion"].get("permitir_web", True):
        herramientas += HERRAMIENTAS_WEB
    return herramientas


def _archivo_settings(ctx, fase: str) -> Path:
    """Ajustes de la sesión: hook del guardián + reglas de denegación."""
    hook = f'"{sys.executable}" -m kitclaude.nucleo.seguridad.hook'
    ajustes = {
        "hooks": {"PreToolUse": [{
            "matcher": "Bash|Read|Edit|Write|MultiEdit|NotebookEdit|Grep|Glob|WebFetch",
            "hooks": [{"type": "command", "command": hook}],
        }]},
        "permissions": {"deny": REGLAS_DENEGAR},
    }
    ruta = ctx.ruta("sesiones", f"ajustes-{fase}.json")
    ruta.write_text(json.dumps(ajustes, indent=2), encoding="utf-8")
    return ruta


def construir_comando(ctx, fase: str, modelo: str, limite_usd: float) -> list[str]:
    cfg = ctx.cfg["claude"]
    comando = list(cfg["comando"])
    comando[0] = shutil.which(comando[0]) or comando[0]
    herramientas = herramientas_para(ctx, fase)
    cmd = comando + [
        "-p", "--output-format", "json", "--model", modelo,
        "--tools", ",".join(herramientas),          # "" = ninguna herramienta
        "--settings", str(_archivo_settings(ctx, fase)),
    ]
    if math.isfinite(limite_usd):
        cmd += ["--max-budget-usd", f"{max(limite_usd, 0.01):.2f}"]
    if cfg.get("aislar", True):
        cmd += ["--strict-mcp-config"]
    if herramientas:
        cmd += ["--allowedTools", ",".join(herramientas)]
    return cmd


def ejecutar(ctx, prompt: str, fase: str, presupuesto: Presupuesto, cwd: Path | None = None,
             modelo: str | None = None, tope_usd: float | None = None) -> Respuesta:
    """Lanza una sesión nueva de Claude Code y devuelve su respuesta.

    Lanza LimiteExcedido si el presupuesto ya estaba agotado o se agota con esta sesión.
    """
    presupuesto.verificar()
    cwd = Path(cwd or ctx.raiz)
    cfg = ctx.cfg["claude"]
    modelo = modelo or (cfg["modelo_barato"] if fase in FASES_BARATAS else cfg["modelo"])
    limite = presupuesto.restante_usd()
    if tope_usd is not None:
        limite = min(limite, tope_usd)
    cmd = construir_comando(ctx, fase, modelo, limite)

    # Variables que lee el hook del guardián (también corre como subproceso de Claude).
    paquete = str(Path(__file__).resolve().parent.parent.parent)
    env = os.environ.copy()
    env.update({
        "KIT_RAIZ": str(ctx.raiz),
        "KIT_PROYECTO": str(cwd),
        "KIT_SESION": fase,
        "KIT_PROHIBIDOS": json.dumps(ctx.cfg["seguridad"].get("comandos_prohibidos_extra", [])),
        "PYTHONPATH": paquete + os.pathsep + env.get("PYTHONPATH", ""),
    })
    restante = presupuesto.restante_seg()
    timeout = restante if math.isfinite(restante) else None

    inicio = time.monotonic()
    try:
        proc = subprocess.run(cmd, input=PREAMBULO + "\n\n" + prompt, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", cwd=cwd, env=env,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        auditoria.registrar(ctx, "sesion", fase=fase, modelo=modelo, ok=False, costo_usd=0.0,
                            segundos=round(time.monotonic() - inicio, 1), error="timeout",
                            cwd=str(cwd))
        raise LimiteExcedido(f"Tope de tiempo de '{presupuesto.nombre}' alcanzado durante la sesión de {fase}")
    segundos = time.monotonic() - inicio

    try:
        datos = json.loads(proc.stdout)
    except json.JSONDecodeError:
        datos = {}
    costo = float(datos.get("total_cost_usd") or 0.0)
    texto = datos.get("result") or ""
    ok = proc.returncode == 0 and not datos.get("is_error", False)
    error = "" if ok else (proc.stderr.strip() or texto or datos.get("subtype", ""))[-1000:]
    presupuesto.gastar(costo)

    auditoria.registrar(ctx, "sesion", fase=fase, modelo=modelo, ok=ok, costo_usd=costo,
                        segundos=round(segundos, 1), sesion=datos.get("session_id"),
                        herramientas=herramientas_para(ctx, fase), cwd=str(cwd),
                        prompt_caracteres=len(prompt), respuesta=texto[:500], error=error[:300])
    respuesta = Respuesta(texto=texto, costo_usd=costo, segundos=segundos, ok=ok,
                          sesion=datos.get("session_id"), error=error)
    presupuesto.verificar()  # si esta sesión agotó el presupuesto: detener y avisar
    return respuesta


def extraer_json(texto: str):
    """Extrae el primer bloque JSON (lista u objeto) de una respuesta de texto."""
    for abre, cierra in (("[", "]"), ("{", "}")):
        i, j = texto.find(abre), texto.rfind(cierra)
        if i != -1 and j > i:
            try:
                return json.loads(texto[i:j + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("La respuesta de Claude no contiene JSON válido")
