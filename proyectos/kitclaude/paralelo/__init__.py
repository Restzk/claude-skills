"""Sistema 4: N instancias de Claude Code en paralelo, cada una en su git worktree.

orquestador.ejecutar() -> crea worktrees, lanza un enfoque por instancia, evalúa y elige.
orquestador.aplicar()  -> muestra el ganador; fusiona y limpia SOLO con tu aprobación.
"""
