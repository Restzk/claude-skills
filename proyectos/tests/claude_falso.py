"""Simulador de Claude Code para las pruebas: 0 tokens, 0 red.

Imita `claude -p --output-format json`: lee el prompt por stdin y responde con el JSON de
resultado. Qué responde lo decide un "guion" (archivo JSON en KIT_FALSO_GUION):

[
  {"si_contiene": "enfoque: simple", "resultado": "...", "escribir": {"a.txt": "hola"}, "costo": 0.01},
  {"resultado": "..."}
]

- Los pasos con `si_contiene` se usan cada vez que el prompt contiene ese texto (no se gastan).
- Los pasos sin condición se usan una sola vez, en orden.
- `escribir` crea archivos (relativos al directorio de trabajo) para simular ediciones de Claude.
Cada llamada se anota en <guion>.log (argumentos y prompt) para que las pruebas la revisen.
"""
import json
import os
import sys
from pathlib import Path


def main() -> int:
    prompt = sys.stdin.read()
    guion_ruta = Path(os.environ["KIT_FALSO_GUION"])
    guion = json.loads(guion_ruta.read_text(encoding="utf-8"))
    usados_ruta = Path(str(guion_ruta) + ".usados")
    usados = json.loads(usados_ruta.read_text()) if usados_ruta.exists() else []

    with open(str(guion_ruta) + ".log", "a", encoding="utf-8") as f:
        f.write(json.dumps({"args": sys.argv[1:], "cwd": os.getcwd(), "prompt": prompt}) + "\n")

    paso = None
    for i, p in enumerate(guion):
        if "si_contiene" in p:
            if p["si_contiene"] in prompt:
                paso = p
                break
        elif i not in usados:
            paso = p
            usados.append(i)
            usados_ruta.write_text(json.dumps(usados))
            break
    paso = paso or {"resultado": "(sin guion)"}

    for ruta, contenido in paso.get("escribir", {}).items():
        destino = Path.cwd() / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(contenido, encoding="utf-8")

    print(json.dumps({
        "type": "result", "subtype": "success", "is_error": bool(paso.get("error", False)),
        "result": paso.get("resultado", ""), "total_cost_usd": paso.get("costo", 0.01),
        "session_id": f"falsa-{len(usados)}", "duration_ms": 5, "num_turns": 1,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
