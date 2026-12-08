"""Pruebas del Sistema 4 con Claude simulado (0 tokens)."""
import json
import unittest

from kitclaude.paralelo import orquestador
from tests.base import PruebaConRepo

SIMPLE = {"si_contiene": "Enfoque: simple", "resultado": "simple", "escribir": {"hola.txt": "ok"}}
ROBUSTO = {"si_contiene": "Enfoque: robusto", "resultado": "robusto",
           "escribir": {"hola.txt": "ok", "pruebas_extra.txt": "a\nb\nc\nd\ne\nf\n"}}
DISENO_MALO = {"si_contiene": "Enfoque: diseno", "resultado": "diseño", "escribir": {"hola.txt": "mal"}}


class Paralelo(PruebaConRepo):
    def test_elige_el_que_pasa_y_es_mas_chico(self):
        self.poner_guion([SIMPLE, ROBUSTO, DISENO_MALO])
        res = orquestador.ejecutar(self.ctx, "crear hola.txt con ok", salida=lambda *_: None)
        self.assertEqual(res.ganador.enfoque, "simple")
        self.assertIn("más chico", res.razon)
        por_enfoque = {c.enfoque: c for c in res.candidatos}
        self.assertFalse(por_enfoque["diseno"].verif_ok)
        # Cada instancia corrió aislada en su propio worktree.
        cwds = {l["cwd"] for l in self.llamadas()}
        self.assertEqual(len(cwds), 3)
        self.assertFalse((self.raiz / "hola.txt").exists())

    def test_fusiona_y_limpia_solo_con_aprobacion(self):
        self.poner_guion([SIMPLE, ROBUSTO, DISENO_MALO])
        res = orquestador.ejecutar(self.ctx, "crear hola.txt", salida=lambda *_: None)
        # Sin aprobación: nada cambia.
        self.assertFalse(orquestador.aplicar(self.ctx, res, confirmar=lambda _: False, salida=lambda *_: None))
        self.assertFalse((self.raiz / "hola.txt").exists())
        self.assertTrue(all(c.ruta.exists() for c in res.candidatos))
        # Con aprobación: fusiona y borra las copias.
        self.assertTrue(orquestador.aplicar(self.ctx, res, confirmar=lambda _: True, salida=lambda *_: None))
        self.assertEqual((self.raiz / "hola.txt").read_text(encoding="utf-8"), "ok")
        self.assertFalse(any(c.ruta.exists() for c in res.candidatos))
        self.assertNotIn("kit/", self._git("branch", "--list"))

    def test_empate_llama_al_juez(self):
        b = dict(SIMPLE, si_contiene="Enfoque: robusto")
        juez = {"si_contiene": "Eres juez", "resultado": json.dumps({"ganador": "B", "razon": "más claro"})}
        self.poner_guion([juez, SIMPLE, b])
        res = orquestador.ejecutar(self.ctx, "crear hola.txt", n=2, salida=lambda *_: None)
        self.assertIn("juez", res.razon)
        prompts = [l["prompt"] for l in self.llamadas()]
        self.assertTrue(any("Eres juez" in p for p in prompts))
        juez_args = [l["args"] for l in self.llamadas() if "Eres juez" in l["prompt"]][0]
        self.assertEqual(juez_args[juez_args.index("--tools") + 1], "")  # juez sin herramientas

    def test_ninguno_pasa(self):
        self.poner_guion([DISENO_MALO, dict(DISENO_MALO, si_contiene="Enfoque: simple")])
        res = orquestador.ejecutar(self.ctx, "x", n=1, salida=lambda *_: None)
        self.assertIsNone(res.ganador)

    def test_tope_comun_repartido(self):
        self.poner_guion([SIMPLE, ROBUSTO, DISENO_MALO])
        self.ctx.cfg["limites"]["costo_paralelo_usd"] = 3.0
        orquestador.ejecutar(self.ctx, "x", salida=lambda *_: None)
        for l in self.llamadas():
            self.assertEqual(l["args"][l["args"].index("--max-budget-usd") + 1], "1.00")


if __name__ == "__main__":
    unittest.main()
