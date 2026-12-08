"""Lista de comandos prohibidos (punto 2) y protección de rutas sensibles.

Lo usa el hook PreToolUse: se evalúa ANTES de que Claude ejecute una herramienta.
Criterio: ante la duda, bloquear (por ejemplo, un `rm` con variables que no se pueden resolver).
"""
from __future__ import annotations

import fnmatch
import os
import re
import shlex
from pathlib import Path

# (expresión regular, razón). Se buscan sin distinguir mayúsculas en todo el comando.
_PATRONES: list[tuple[str, str]] = [
    # [^|;&\n]* salta opciones globales de git (git -C x push, git -c a=b push...).
    (r"\bgit\b[^|;&\n]*\spush\b", "git push: sólo lo haces tú, con aprobación"),
    (r"\bgit\b[^|;&\n]*\s(merge|rebase|filter-branch)\b|\bgh\s+pr\s+merge\b",
     "fusionar o reescribir historia requiere tu aprobación (lo hace el kit)"),
    (r"\bgit\b[^|;&\n]*\sbranch\s+-D\b|\bgit\b[^|;&\n]*\sreflog\s+expire\b", "borrado irreversible en git"),
    # El estado (.kit/) y la configuración (kit.toml) del kit no se tocan desde Claude.
    (r"(^|[\s\"'=/\\])\.kit([/\\\s\"']|$)|\bkit\.toml\b|\.kitclaude\b|\bKIT_SELLOS\b",
     "estado o configuración del kit (protegidos)"),
    (r"\b(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^|\n]*\|\s*(sudo\s+)?"
     r"(sh|bash|zsh|dash|python3?|perl|ruby|node|iex|invoke-expression|pwsh|powershell)\b",
     "descargar y ejecutar código remoto (curl | sh)"),
    (r"\b(sh|bash|zsh)\s+<\(\s*(curl|wget)\b", "descargar y ejecutar código remoto"),
    (r"\b(iex|invoke-expression)\b.*\b(downloadstring|iwr|irm|invoke-webrequest|invoke-restmethod)\b",
     "descargar y ejecutar código remoto"),
    (r"\b(sudo|doas|runas)\b", "elevación de privilegios"),
    (r"\b(chown|chgrp|takeown|icacls|cacls|setfacl)\b", "cambio de permisos del sistema"),
    (r"\bset-executionpolicy\b|\breg(\.exe)?\s+(add|delete|import)\b|\bsetx\b|\bsysctl\s+-w\b",
     "cambio de configuración del sistema"),
    (r"\b(mkfs(\.\w+)?|fdisk|diskpart)\b|\bdd\s+if=|\bformat\s+[a-z]:", "operación destructiva de disco"),
    (r"\b(npm|pnpm|yarn)\s+publish\b|\btwine\s+upload\b|\bcargo\s+publish\b|\bgem\s+push\b"
     r"|\bterraform\s+(apply|destroy)\b|\bkubectl\s+(apply|delete|create|replace)\b"
     r"|\bhelm\s+(install|upgrade|uninstall)\b|\b(vercel|netlify)\b.*--prod\b"
     r"|\bfly(ctl)?\s+deploy\b|\bgcloud\b.*\bdeploy\b|\bdocker\s+push\b",
     "publicar o desplegar requiere tu aprobación"),
    (r"(^|[\s\"'=/\\~:])\.ssh([/\\\s\"']|$)", "acceso a ~/.ssh"),
    (r"(^|[\s\"'=/\\~:])\.(aws|gnupg|docker/config\.json)([/\\\s\"']|$)",
     "acceso a credenciales del sistema"),
]

# .env, .env.local, .env.production... pero NO .env.example / .sample / .template / .dist
_ENV_EN_COMANDO = re.compile(
    r"(?<![\w.])\.env(?:\.(?!(?:example|sample|template|dist)(?![\w.-]))[\w.-]+)?(?![\w.])",
    re.IGNORECASE)
_ENV_NOMBRE = re.compile(r"\.env(\.(?!(example|sample|template|dist)$)[\w.-]+)?", re.IGNORECASE)

_BORRAR = {"rm", "rmdir", "remove-item", "ri", "rd", "del", "erase", "unlink", "shred"}
_ESTILO_WINDOWS = {"rd", "rmdir", "del", "erase"}
_PREFIJOS = {"time", "nohup", "command", "builtin", "exec", "xargs", "nice"}
_SENSIBLES = {".ssh", ".aws", ".gnupg"}


def _tokens(segmento: str) -> list[str]:
    try:
        partes = shlex.split(segmento, posix=False)
    except ValueError:
        partes = segmento.split()
    return [p.strip("\"'") for p in partes if p.strip("\"'")]


def _resolver(objetivo: str, cwd: Path) -> Path:
    p = Path(os.path.expanduser(objetivo))
    if not p.is_absolute():
        p = cwd / p
    # resolve() sigue enlaces simbólicos: un symlink dentro del proyecto que apunta afuera cuenta como afuera.
    return Path(os.path.normpath(p)).resolve()


def fuera_del_proyecto(objetivo: str, raiz: Path, cwd: Path) -> bool:
    """True si borrar/modificar `objetivo` podría afectar algo fuera del proyecto.

    También cuenta como "fuera" la raíz misma y su carpeta .git: borrarlas destruye el proyecto.
    """
    if any(c in objetivo for c in "$%`") or objetivo.startswith("~"):
        return True  # variables o el home: no se puede verificar, se bloquea
    if os.name != "nt" and re.match(r"^[A-Za-z]:[\\/]", objetivo):
        return True  # ruta absoluta de Windows evaluada en otro sistema
    p = _resolver(objetivo, cwd)
    try:
        relativa = p.relative_to(raiz)
    except ValueError:
        return True
    partes = relativa.parts
    return len(partes) == 0 or partes[0] == ".git"


def verificar_ruta(ruta: str | None, raiz: Path, escritura: bool) -> str | None:
    """Razón del bloqueo para una herramienta de archivos (Read/Edit/Write...), o None."""
    if not ruta:
        return None
    raiz = Path(raiz).resolve()
    p = _resolver(ruta, raiz)
    if _SENSIBLES & {x.lower() for x in p.parts}:
        return f"acceso a credenciales del sistema: {ruta}"
    if _ENV_NOMBRE.fullmatch(p.name):
        return f"acceso a archivo de secretos .env: {ruta}"
    if escritura and fuera_del_proyecto(str(p), raiz, raiz):
        return f"escritura fuera del proyecto: {ruta}"
    if escritura and (p.name == "kit.toml" or ".kit" in p.parts):
        return f"estado o configuración del kit (protegidos): {ruta}"
    return None


_NOMBRES_SECRETOS = (".env", ".env.local", ".env.production", ".ssh", ".aws", ".gnupg",
                     "id_rsa", "id_ed25519")


def _expandir_llaves(segmento: str) -> list[str]:
    """Expande {a,b} (como hacen los globs) para revisar cada alternativa."""
    m = re.search(r"\{([^{}]*)\}", segmento)
    if not m:
        return [segmento]
    res = []
    for opcion in m.group(1).split(","):
        res += _expandir_llaves(segmento[:m.start()] + opcion + segmento[m.end():])
    return res[:200]


def verificar_patron(patron: str | None) -> str | None:
    """Patrones de Grep/Glob que podrían alcanzar secretos (.env, ~/.ssh...).

    No basta con buscar el texto ".env": `.[e]nv`, `.e?v` o `{.env,x}` también lo alcanzan, así que
    cada tramo del patrón se compara (como glob) contra nombres de secretos conocidos.
    """
    if not patron:
        return None
    if _ENV_EN_COMANDO.search(patron) or re.search(r"\.(ssh|aws|gnupg)\b", patron, re.IGNORECASE):
        return f"el patrón de búsqueda podría leer secretos: {patron}"
    # Normaliza la sintaxis glob para que fnmatch la entienda igual que el buscador real:
    # `[^x]` (negación) -> `[!x]`, y los escapes `\x` -> `x`.
    # Se revisan DOS lecturas, porque depende del buscador y del sistema:
    #   a) `\` como separador de carpetas (Windows), sin quitar escapes;
    #   b) `\` como escape (glob POSIX), quitándolos.
    # Si cualquiera de las dos alcanza un secreto, se bloquea.
    base = re.sub(r"\[\^", "[!", patron)
    lecturas = [re.split(r"[/\\]", base), re.split(r"/", re.sub(r"\\(.)", r"\1", base))]
    for segmentos in lecturas:
        for segmento in segmentos:
            if segmento in ("", "*", "**"):
                continue
            for alternativa in _expandir_llaves(segmento):
                if any(fnmatch.fnmatchcase(n, alternativa.lower()) for n in _NOMBRES_SECRETOS):
                    return f"el patrón de búsqueda podría leer secretos: {patron}"
    return None


def verificar_busqueda(ruta: str | None, raiz: Path) -> str | None:
    """Grep/Glob desde el home (o una carpeta que lo contiene) alcanzaría ~/.ssh y otros secretos."""
    if not ruta:
        return None
    p = _resolver(ruta, Path(raiz).resolve())
    casa = Path.home().resolve()
    if casa == p or casa.is_relative_to(p):
        return f"búsqueda desde una carpeta que contiene tu home: {ruta}"
    return None


def evaluar_comando(comando: str, raiz: Path, cwd: Path | None = None,
                    extra: list[str] | tuple[str, ...] = ()) -> str | None:
    """Devuelve la razón por la que `comando` está prohibido, o None si está permitido."""
    raiz = Path(raiz).resolve()
    cwd = Path(cwd).resolve() if cwd else raiz

    for patron, razon in _PATRONES + [(e, "comando prohibido por la configuración") for e in extra]:
        if re.search(patron, comando, re.IGNORECASE | re.MULTILINE):
            return razon
    if _ENV_EN_COMANDO.search(comando):
        return "acceso a archivos .env"

    # Análisis por segmentos: borrados y chmod fuera del proyecto; `cd` cambia el directorio.
    for segmento in re.split(r"\|\||&&|;|\||\n", comando):
        toks = _tokens(segmento)
        while toks and (toks[0].lower() in _PREFIJOS or re.match(r"^\w+=", toks[0])):
            toks.pop(0)
        if not toks:
            continue
        nombre = os.path.basename(toks[0]).lower().removesuffix(".exe")
        argumentos = toks[1:]
        if nombre == "cd" and argumentos:
            if any(c in argumentos[0] for c in "$%`"):
                cwd = Path("/")  # destino desconocido: lo que siga se trata como externo
            else:
                cwd = _resolver(argumentos[0], cwd)
        elif nombre in _BORRAR:
            objetivos = [a for a in argumentos if not a.startswith("-")
                         and not (nombre in _ESTILO_WINDOWS and re.fullmatch(r"/[a-zA-Z]", a))]
            for objetivo in objetivos:
                if fuera_del_proyecto(objetivo, raiz, cwd):
                    return f"borrado fuera del proyecto: {objetivo}"
        elif nombre == "ln" and any(a.startswith("-") and "s" in a for a in argumentos):
            for objetivo in [a for a in argumentos if not a.startswith("-")]:
                if fuera_del_proyecto(objetivo, raiz, cwd):
                    return f"enlace simbólico hacia fuera del proyecto: {objetivo}"
        elif nombre == "chmod":
            objetivos = [a for a in argumentos if not a.startswith("-")][1:]
            for objetivo in objetivos:
                if fuera_del_proyecto(objetivo, raiz, cwd):
                    return f"cambio de permisos fuera del proyecto: {objetivo}"
    return None
