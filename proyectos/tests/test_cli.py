"""Prueba de principio a fin por la línea de comandos (0 tokens)."""
import contextlib
import io
import json
import unittest

from kitclaude.cli import main
from tests.base import PruebaConRepo


class CLI(PruebaConRepo):
    def kit(self, *args) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            codigo = main(["--proyecto", str(self.raiz), *args])
        return codigo, buf.getvalue()

    def test_flujo_completo(self):
        spec = self.dir / "spec.md"
        spec.write_text("Crear hola.txt que diga ok", encoding="utf-8")
        plan = [{"titulo": "Crear hola.txt", "descripcion": "", "criterio": "dice ok", "verificacion": None}]
        self.poner_guion([
            {"resultado": json.dumps(plan)},
            {"resultado": "hecho", "escribir": {"hola.txt": "ok"}, "costo": 0.05},
        ])
        codigo, salida = self.kit("plan", str(spec))
        self.assertEqual(codigo, 0, salida)
        self.assertIn("T1. Crear hola.txt", salida)
        codigo, salida = self.kit("ejecutar")
        self.assertEqual(codigo, 0, salida)
        codigo, salida = self.kit("estado")
        self.assertIn("hecha", salida)
        self.assertIn("gasto total", salida)
        codigo, salida = self.kit("errores", "metricas")
        self.assertIn("100%", salida)
        codigo, salida = self.kit("auditoria")
        self.assertIn("Sesiones de Claude: 2", salida)

    def test_seguridad_detecta_secreto(self):
        (self.raiz / "x.py").write_text("token = 'ghp_" + "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bC1eF3hJ5'\n", encoding="utf-8")
        codigo, salida = self.kit("seguridad")
        self.assertEqual(codigo, 1)
        self.assertIn("SECRETO", salida)


if __name__ == "__main__":
    unittest.main()
