"""Chequeo de seguridad obligatorio, compartido por todos los sistemas.

`chequear()` corre los puntos 3, 4 y 5 (secretos, análisis estático y dependencias) sobre los
cambios respecto de un punto de control. Los sistemas sólo commitean si `Informe.ok` es True.
Los puntos 1, 2, 6, 7, 8 y 9 viven en claude.py, hook.py, inyeccion.py, aprobacion.py,
presupuesto.py y auditoria.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .. import auditoria, gitutil
from .dependencias import ResultadoDependencias, auditar
from .estatico import ResultadoEstatico, analizar
from .secretos import Hallazgo, escanear_diff


@dataclass
class Informe:
    ok: bool
    secretos: list[Hallazgo] = field(default_factory=list)
    estatico: ResultadoEstatico = field(default_factory=lambda: ResultadoEstatico(True))
    dependencias: ResultadoDependencias = field(default_factory=ResultadoDependencias)
    configuracion: list[str] = field(default_factory=list)

    def bloqueos(self) -> list[str]:
        return ([f"SECRETO: {h}" for h in self.secretos]
                + [f"ESTÁTICO: {h}" for h in self.estatico.hallazgos]
                + [f"DEPENDENCIA: {h}" for h in self.dependencias.hallazgos]
                + [f"CONFIGURACIÓN: {h}" for h in self.configuracion])

    def texto(self) -> str:
        """Resumen corto (también se usa como contexto de error para reintentos)."""
        if self.ok:
            avisos = self.estatico.avisos + self.dependencias.avisos
            return "Chequeo de seguridad OK" + (f" ({len(avisos)} avisos)" if avisos else "")
        return "Chequeo de seguridad FALLÓ:\n" + "\n".join(f"- {b}" for b in self.bloqueos())


def chequear(ctx, raiz: Path | None = None, base: str = "HEAD") -> Informe:
    raiz = Path(raiz or ctx.raiz)
    diff = gitutil.diff_preparado(raiz, base)
    archivos = gitutil.archivos_cambiados(raiz, base)
    secretos = escanear_diff(diff)
    estatico = analizar(ctx, raiz, archivos)
    if ctx.cfg["seguridad"].get("auditar_dependencias", True):
        deps = auditar(ctx, raiz, base)
    else:
        deps = ResultadoDependencias()
    # Claude no debe poder relajar los controles editando la configuración del kit.
    configuracion = [f"{a} modificado: revísalo y commitéalo tú" for a in archivos
                     if Path(a).name == "kit.toml" or Path(a).parts[:1] == (".kit",)]
    informe = Informe(ok=not secretos and estatico.ok and deps.ok and not configuracion,
                      secretos=secretos, estatico=estatico, dependencias=deps, configuracion=configuracion)
    auditoria.registrar(ctx, "chequeo_seguridad", raiz=str(raiz), base=base, ok=informe.ok,
                        archivos=len(archivos), bloqueos=informe.bloqueos()[:20],
                        escaner=estatico.herramienta)
    return informe
