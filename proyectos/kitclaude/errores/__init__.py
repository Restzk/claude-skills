"""Sistema 2: análisis de errores y mejora de prompts.

registro    -> guarda cada fallo (tarea, prompt, respuesta, salida) y cada intento.
analizador  -> agrupa fallos por firma y, sólo para patrones repetidos, pide a Claude reglas.
reglas      -> propuestas pendientes; se aplican SOLO si el usuario las aprueba.
metricas    -> tasa de éxito antes y después de cada regla.
"""
from .registro import registrar_fallo, registrar_intento
from .reglas import reglas_activas

__all__ = ["registrar_fallo", "registrar_intento", "reglas_activas"]
