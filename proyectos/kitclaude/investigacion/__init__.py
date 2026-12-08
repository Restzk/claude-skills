"""Sistema 3: investigación previa de SOLO LECTURA.

recolector  -> archivos relacionados, cambios recientes en git y versiones de librerías (0 tokens).
investigador-> resumen corto (archivos clave, APIs con versión, riesgos, plan), en caché.
"""
from .investigador import investigar

__all__ = ["investigar"]
