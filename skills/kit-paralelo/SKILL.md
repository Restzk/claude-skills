---
name: kit-paralelo
description: Resuelve una misma tarea con varias instancias de Claude Code en paralelo, cada una en su propio git worktree y con un enfoque distinto (simple, robusto, mejor diseño), evalúa los resultados y propone el mejor. Úsala para tareas importantes o con varias soluciones posibles.
---

# Instancias en paralelo (Sistema 4)

## Pasos
1. Avisa al usuario que cuesta hasta N veces más (tope común: `[limites] costo_paralelo_usd`).
2. `kit paralelo "<tarea>" [--n 3] [--verificacion "<comando>"]`.
3. El kit evalúa en este orden: pasa la verificación → pasa el chequeo de seguridad → cambio más chico. Si hay empate, Claude actúa como juez comparando los diffs.
4. Se muestra una tabla y el ganador con la razón. El kit pregunta (interactivo) si fusionar y si borrar las copias.

## Reglas
- NUNCA fusiones ni borres worktrees sin la confirmación del usuario.
- Si el usuario no fusiona, el ganador queda en `.kit/worktrees/` (rama `kit/<id>/<enfoque>`) para revisarlo.
- El árbol de trabajo debe estar limpio antes de empezar.
