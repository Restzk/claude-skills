---
name: kit-errores
description: Analiza los fallos acumulados por el kit, encuentra patrones repetidos y propone reglas o prompts mejorados que sólo se aplican con aprobación del usuario; mide si las reglas mejoran la tasa de éxito. Úsala cuando el usuario pregunte por qué fallan las tareas o quiera mejorar los prompts.
---

# Análisis de errores y mejora de prompts (Sistema 2)

Los fallos se registran solos durante `kit ejecutar` en `.kit/fallos.jsonl`.

## Pasos
1. `kit errores analizar`: agrupa fallos por firma y, sólo para patrones con varias repeticiones, pide reglas (una llamada, modelo barato).
2. Muestra al usuario cada propuesta (`kit errores listar`) con su razón y cuántos fallos cubre.
3. NUNCA apruebes por tu cuenta. El usuario corre `kit errores aprobar P1` (pide confirmación interactiva) o `kit errores rechazar P1`.
4. Tras nuevas ejecuciones, `kit errores metricas` compara la tasa de éxito antes y después de cada regla. Advierte si hay pocos intentos (puede ser ruido).

Las reglas aprobadas viven en `.kit/reglas.md` y se inyectan en el prompt de cada tarea.
