---
name: kit-andamiaje
description: Ejecuta una tarea larga o una especificación completa dividiéndola en tareas pequeñas verificables, cada una en una sesión nueva de Claude Code, con puntos de control en git, reintentos y bloqueo. Úsala cuando el usuario pida implementar algo grande, "de principio a fin", o retomar un trabajo largo.
---

# Andamiaje para tareas largas (Sistema 1)

Requiere el paquete `kitclaude` (`pip install -e proyectos` desde el repo claude-skills) y un repo git limpio.

## Pasos
1. Si no existe `kit.toml` en la raíz: `kit init`. Revisa que el comando `[andamiaje] verificacion` sea el correcto (tests, linter o build) y díselo al usuario.
2. Escribe la especificación en `spec.md` (o usa la que dio el usuario) y corre `kit plan spec.md`.
3. Muestra el plan al usuario (tareas + criterio de terminado) y espera su OK antes de seguir.
4. Corre `kit ejecutar`. Cada tarea se ejecuta en una sesión nueva; si la verificación y el chequeo de seguridad pasan, se crea un commit de punto de control.
5. Al terminar, corre `kit estado` y resume: tareas hechas, bloqueadas (con su último error) y gasto.

## Reglas
- No edites `.kit/` a mano salvo que el usuario lo pida: es el estado para retomar.
- Una tarea bloqueada deja sus cambios descartados en `.kit/descartes/<ID>.patch`. Propón ajustar la spec o la tarea y luego `kit ejecutar --reintentar-bloqueadas`.
- Si el kit se detiene por un tope de costo o tiempo, informa al usuario; no subas los topes sin su permiso.
- Nunca hagas `git push`: el usuario decide.
