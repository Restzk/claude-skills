"""Límites de gasto y de tiempo (punto 8 del chequeo de seguridad).

Un Presupuesto puede tener un padre: el gasto de una tarea también cuenta para el de la corrida.
"""
from __future__ import annotations

import math
import threading
import time


class LimiteExcedido(Exception):
    """Se superó un tope de costo o de tiempo: el kit se detiene y avisa."""


class Presupuesto:
    def __init__(self, nombre: str, costo_max_usd: float = math.inf,
                 tiempo_max_seg: float = math.inf, padre: "Presupuesto | None" = None):
        self.nombre = nombre
        self.costo_max = float(costo_max_usd)
        self.tiempo_max = float(tiempo_max_seg)
        self.padre = padre
        self.gastado = 0.0
        self.inicio = time.monotonic()
        self._candado = threading.Lock()

    def transcurrido(self) -> float:
        return time.monotonic() - self.inicio

    def restante_usd(self) -> float:
        propio = self.costo_max - self.gastado
        return min(propio, self.padre.restante_usd()) if self.padre else propio

    def restante_seg(self) -> float:
        propio = self.tiempo_max - self.transcurrido()
        return min(propio, self.padre.restante_seg()) if self.padre else propio

    def gastar(self, usd: float) -> None:
        with self._candado:
            self.gastado += usd
        if self.padre:
            self.padre.gastar(usd)

    def verificar(self) -> None:
        """Lanza LimiteExcedido si este presupuesto o alguno de sus padres está agotado."""
        if self.gastado >= self.costo_max:
            raise LimiteExcedido(
                f"Tope de costo de '{self.nombre}' alcanzado: US${self.gastado:.2f} de US${self.costo_max:.2f}")
        if self.transcurrido() >= self.tiempo_max:
            raise LimiteExcedido(
                f"Tope de tiempo de '{self.nombre}' alcanzado: {self.transcurrido():.0f}s de {self.tiempo_max:.0f}s")
        if self.padre:
            self.padre.verificar()
