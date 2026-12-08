"""Kit para hacer a Claude Code más confiable en tareas largas.

Sistemas:
  andamiaje      -> Sistema 1: tareas largas divididas, verificadas y con puntos de control.
  errores        -> Sistema 2: registro de fallos, patrones y reglas aprobadas por el usuario.
  investigacion  -> Sistema 3: contexto previo de solo lectura.
  paralelo       -> Sistema 4: N instancias en worktrees y elección de la mejor.
  nucleo         -> configuración, ejecutor de Claude y chequeo de seguridad compartidos.
"""

__version__ = "0.1.0"
