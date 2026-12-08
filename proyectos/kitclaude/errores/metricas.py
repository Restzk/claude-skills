"""¿Las reglas ayudan? Compara la tasa de éxito de los intentos antes y después de cada una."""
from __future__ import annotations

from . import reglas
from .registro import leer_intentos


def _tasa(intentos: list[dict]) -> dict:
    total = len(intentos)
    ok = sum(1 for i in intentos if i["ok"])
    return {"ok": ok, "total": total, "tasa": round(ok / total, 3) if total else None}


def calcular(ctx) -> dict:
    intentos = leer_intentos(ctx)
    por_version: dict[int, list[dict]] = {}
    for i in intentos:
        por_version.setdefault(i.get("reglas_version", 0), []).append(i)
    por_regla = []
    for p in reglas.listar(ctx, reglas.APROBADA):
        v = p["version"]
        antes = [i for i in intentos if i.get("reglas_version", 0) < v]
        despues = [i for i in intentos if i.get("reglas_version", 0) >= v]
        por_regla.append({"id": p["id"], "regla": p["regla"], "antes": _tasa(antes), "despues": _tasa(despues)})
    return {"global": _tasa(intentos),
            "por_version": {v: _tasa(l) for v, l in sorted(por_version.items())},
            "por_regla": por_regla}


def formatear(m: dict) -> str:
    def f(t):
        return "sin datos" if t["tasa"] is None else f"{t['tasa'] * 100:.0f}% ({t['ok']}/{t['total']})"
    lineas = [f"Tasa de éxito global por intento: {f(m['global'])}", "", "Por versión de reglas:"]
    lineas += [f"  v{v}: {f(t)}" for v, t in m["por_version"].items()]
    if m["por_regla"]:
        lineas += ["", "Por regla (antes -> después):"]
        for r in m["por_regla"]:
            mejora = ""
            if r["antes"]["tasa"] is not None and r["despues"]["tasa"] is not None:
                delta = (r["despues"]["tasa"] - r["antes"]["tasa"]) * 100
                mejora = f"  [{delta:+.0f} puntos]"
            lineas.append(f"  {r['id']}: {f(r['antes'])} -> {f(r['despues'])}{mejora}  «{r['regla'][:70]}»")
        lineas.append("Nota: con pocos intentos la diferencia puede ser ruido; mira el total.")
    return "\n".join(lineas)
