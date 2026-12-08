# claude-skills — Kit para hacer a Claude Code más confiable en tareas largas

Cuando Claude Code trabaja en tareas largas puede desviarse, olvidar lo que ya hizo, cometer el
mismo error varias veces o detenerse antes de terminar. Este kit lo resuelve con **4 sistemas** y un
**chequeo de seguridad obligatorio**, gastando la **menor cantidad posible de tokens**.

| Sistema | Qué hace | Comando |
|---|---|---|
| 1. Andamiaje | Divide una especificación en tareas verificables, ejecuta cada una en una sesión nueva, verifica, guarda un punto de control en git, reintenta y bloquea | `kit plan` / `kit ejecutar` |
| 2. Errores | Registra fallos, encuentra patrones, propone reglas (que **tú** apruebas) y mide si ayudan | `kit errores ...` |
| 3. Investigación | Antes de cada tarea reúne contexto en **solo lectura** y lo resume | `kit investigar` |
| 4. Paralelo | N instancias en worktrees aislados con enfoques distintos y elección de la mejor | `kit paralelo` |
| Seguridad | Permisos mínimos, comandos prohibidos, secretos, análisis estático, dependencias, inyección de prompts, aprobación humana, topes de gasto y auditoría | `kit seguridad` |

Cada sistema funciona solo y también conectado: el Sistema 1 usa la investigación (3) antes de cada
tarea, registra sus fallos para el Sistema 2 e inyecta las reglas aprobadas, y todos pasan por el
chequeo de seguridad.

## Estructura

```
claude-skills/
├── skills/                      ← Skills para Claude Code (una por sistema)
│   ├── kit-andamiaje/SKILL.md
│   ├── kit-errores/SKILL.md
│   ├── kit-investigacion/SKILL.md
│   ├── kit-paralelo/SKILL.md
│   └── kit-seguridad/SKILL.md (+ ajustes-ejemplo.json con el hook guardián)
└── proyectos/                   ← Código de cada sistema (paquete Python `kitclaude`)
    ├── kitclaude/
    │   ├── kit.toml             ← configuración con valores seguros por defecto
    │   ├── cli.py               ← comando `kit`
    │   ├── nucleo/              ← config, ejecutor de Claude, git, presupuesto, auditoría
    │   │   └── seguridad/       ← guardián (hook), secretos, estático, dependencias, inyección
    │   ├── andamiaje/           ← Sistema 1
    │   ├── errores/             ← Sistema 2
    │   ├── investigacion/       ← Sistema 3
    │   └── paralelo/            ← Sistema 4
    ├── tests/                   ← 51 pruebas con Claude simulado (0 tokens)
    └── pyproject.toml
```

## ¿Por qué Python?

1. La biblioteca estándar trae todo (`subprocess`, `tomllib`, `json`, `unittest`, hilos): **cero dependencias obligatorias** y funciona igual en Windows, macOS y Linux.
2. Claude Code se controla muy bien desde Python con `claude -p --output-format json`, que devuelve costo y duración de cada sesión (base de los topes de gasto y la auditoría).
3. Los escáneres de seguridad (Semgrep, Bandit, pip-audit) son herramientas de Python y se integran sin intermediarios.

## Instalación

Requisitos: Python 3.11+, git y [Claude Code](https://docs.anthropic.com/claude-code) (`claude` en el PATH).

```bash
git clone https://github.com/<tu-usuario>/claude-skills.git
cd claude-skills/proyectos
pip install -e ".[seguridad]"     # instala `kit` + Bandit y pip-audit (recomendado)
```

Semgrep es opcional (cubre más lenguajes): `pip install semgrep` o ver su documentación.

### Instalar las skills en Claude Code

Copia las carpetas de `skills/` a tu carpeta de skills:

```bash
# para todos tus proyectos
cp -r skills/* ~/.claude/skills/
# o sólo para un proyecto
cp -r skills/* <tu-proyecto>/.claude/skills/
```

En Windows (PowerShell): `Copy-Item -Recurse skills\* $HOME\.claude\skills\`

Con las skills instaladas puedes pedirle a Claude Code, por ejemplo, *"implementa spec.md con el
kit de andamiaje"* y seguirá el flujo correcto.

## Configuración

`kit init` copia `kit.toml` a la raíz de tu proyecto. Todo lo que no definas toma el valor seguro
por defecto. Lo más importante:

```toml
[claude]
modelo = "sonnet"          # código
modelo_barato = "haiku"    # investigación, análisis de errores y juez

[limites]
costo_tarea_usd = 2.0      # por tarea
tiempo_tarea_seg = 1200
costo_ejecucion_usd = 20.0 # toda una corrida
costo_paralelo_usd = 6.0   # suma de las N instancias en paralelo

[andamiaje]
verificacion = "python -m unittest"   # ¡ajústalo! ej. "npm test && npm run lint"
reintentos = 3

[seguridad]
escaner_obligatorio = true # sin Semgrep/Bandit, se bloquea el commit
```

## Ejemplo de principio a fin

```bash
cd mi-proyecto            # un repo git con el árbol limpio
kit init                  # crea kit.toml y revisa herramientas

# 1) Especificación
echo "Crear una función parsear_fecha(texto) en fechas.py que acepte 'dd/mm/aaaa'
y 'aaaa-mm-dd', con tests en test_fechas.py." > spec.md

# 2) Plan: tareas con criterio de "terminado" verificable
kit plan spec.md
#   T1. Crear parsear_fecha para dd/mm/aaaa
#      terminado cuando: test_fechas.py::test_ddmmaaaa pasa
#   T2. Agregar formato ISO ...

# 3) Ejecutar (o retomar después de un corte: el estado está en .kit/)
kit ejecutar
#   > T1 Crear parsear_fecha para dd/mm/aaaa
#     OK en el intento 1 (US$0.081)
#   > T2 Agregar formato ISO
#     intento 1 falló (verificacion)
#     OK en el intento 2 (US$0.140)

kit estado                # tareas, gasto total y por fase
git log --oneline         # un commit "kit: T1 ..." por tarea (punto de control)

# 4) Mejorar con los errores acumulados
kit errores analizar      # propone reglas sólo para patrones repetidos
kit errores aprobar P1    # te muestra la regla y pide confirmación
kit errores metricas      # tasa de éxito antes -> después

# 5) Una tarea delicada con 3 enfoques en paralelo
kit paralelo "Agregar soporte de zonas horarias a parsear_fecha"
#   enfoque    verif  seguridad  archivos  líneas    costo
#   simple     ok     ok                2      18    0.120
#   robusto    ok     ok                3      64    0.210
#   diseno     FALLA  -                 2      40    0.150
#   Ganador: simple — Pasa verificación y seguridad con el cambio más chico...
#   ¿Fusionar la versión 'simple' en tu rama actual? [s/N]
#   ¿Borrar 3 copias (worktrees y ramas) descartadas? [s/N]

kit auditoria             # sesiones, comandos usados/bloqueados y costo
```

## Cómo funciona cada sistema

### Sistema 1 — Andamiaje
- `kit plan`: una sesión **sin herramientas** convierte la spec en JSON de tareas con criterio de terminado.
- `kit ejecutar`, por cada tarea: punto de control = `HEAD` → investigación previa (Sistema 3) → **sesión nueva** con la tarea, las reglas aprobadas y las últimas 5 notas de progreso → verificación → chequeo de seguridad → commit.
- Si falla, reintenta pasando sólo la **cola** del error (2000 caracteres). Tras N intentos la tarea queda **bloqueada**, lo descartado se guarda en `.kit/descartes/T#.patch` y se vuelve al punto de control.
- El estado vive en `.kit/tareas.json` y `.kit/progreso.md` (fuera de la conversación). `.kit/` se excluye de git automáticamente.

### Sistema 2 — Errores
- Cada fallo guarda tarea, prompt, respuesta de Claude y salida de la verificación (`.kit/fallos.jsonl`).
- Se agrupan por **firma normalizada** (sin números ni rutas). Sólo los grupos con ≥3 fallos van a Claude, todos en una llamada.
- Las propuestas quedan **pendientes**; se aplican sólo con `kit errores aprobar` y confirmación.
- `kit errores metricas` compara la tasa de éxito por intento antes y después de cada regla.

### Sistema 3 — Investigación
- Local (0 tokens): archivos relacionados por palabras clave, `git log`, manifiestos y versiones instaladas. Nunca lee `.env` ni `~/.ssh`.
- Claude en **solo lectura** (`Read`, `Grep`, `Glob` + web opcional) entrega: archivos clave, APIs y versiones, riesgos y plan.
- Caché por (tarea, commit) y alerta si detecta frases de inyección de prompts.

### Sistema 4 — Paralelo
- Un `git worktree` y una rama `kit/<id>/<enfoque>` por instancia; las N corren a la vez.
- Ranking: verificación → seguridad → hizo cambios → menos líneas/archivos. En empate (±10 %), Claude juez compara los diffs.
- Fusión y limpieza **sólo** con tu confirmación.

## Chequeo de seguridad

| # | Control | Dónde |
|---|---|---|
| 1 | Permisos mínimos: `--tools` por fase (plan/análisis/juez sin herramientas, investigación solo lectura) | `nucleo/claude.py` |
| 2 | Comandos prohibidos vía **hook PreToolUse** real de Claude Code: `rm` fuera del proyecto, `git push`/`--force`, `git merge`, `curl \| sh`, `sudo`, `chmod/chown/icacls` del sistema, `~/.ssh`, `.env`, publicar/desplegar | `nucleo/seguridad/comandos.py`, `hook.py` |
| 3 | Secretos en las líneas agregadas (AWS, GitHub, Anthropic, OpenAI, Slack, Google, Stripe, JWT, claves privadas, URLs con contraseña, `password = "..."` con entropía alta) → bloquea el commit | `secretos.py` |
| 4 | Análisis estático: Semgrep o Bandit; sin escáner, bloquea | `estatico.py` |
| 5 | Dependencias nuevas: pip-audit / npm audit + typosquatting (distancia de edición contra paquetes populares) | `dependencias.py` |
| 6 | Inyección de prompts: contenido externo envuelto en `<datos_no_confiables>` + preámbulo + detección | `inyeccion.py` |
| 7 | Nada irreversible sin aprobación: push nunca; fusión, borrado y reglas piden confirmación (sin terminal = NO) | `aprobacion.py` |
| 8 | Topes de costo y tiempo por tarea, por corrida y por ejecución paralela (`--max-budget-usd` + timeout) | `presupuesto.py` |
| 9 | Auditoría: cada sesión, herramienta, comando bloqueado, commit y fusión en `.kit/auditoria.jsonl` | `auditoria.py` |

## Ahorro de tokens

- **Sesiones cortas y nuevas** por tarea: no se arrastra historial.
- `--tools` carga sólo las herramientas de la fase y `--strict-mcp-config` evita cargar servidores MCP: menos tokens de sistema en cada llamada.
- **Modelo barato** (`haiku`) para investigación, análisis y juez.
- Investigación local primero (0 tokens), resumen con tope de palabras y **caché** por commit.
- Al reintentar se reenvía sólo la cola del error; sólo las últimas 5 notas de progreso.
- Análisis de errores: agrupamiento local, una sola llamada y sólo para patrones repetidos.
- Paralelo: investigación compartida, tope común repartido entre instancias y juez sólo en empates.
- `usar_claude = false` en `[investigacion]` deja la investigación en 0 tokens.

## Pruebas (0 tokens)

```bash
cd proyectos
python -m unittest discover -s tests -t .
```

Las pruebas usan `tests/claude_falso.py`, que imita `claude -p --output-format json` según un guion:
no hay red ni gasto. Cubren los comandos prohibidos, el hook, secretos, typosquatting, inyección,
topes, plan, reintentos, bloqueo y vuelta al punto de control, investigación, reglas, métricas,
paralelo con juez, fusión con aprobación y la línea de comandos de principio a fin.

## Limitaciones conocidas

- El guardián analiza el texto del comando: un comando ofuscado a propósito podría evadirlo. Por eso hay varias capas (reglas `deny` nativas, sin `push`, puntos de control, auditoría) y el guardián falla cerrado ante cualquier error.
- La verificación ejecuta código escrito por Claude (los tests) en tu máquina. Para máxima seguridad, corre el kit dentro de un contenedor o máquina virtual sin credenciales ni acceso a `~/.ssh`.
- Claude no puede editar `kit.toml` ni `.kit/`: si un cambio los toca, el chequeo de seguridad lo bloquea. Además el plan aprobado queda sellado en `~/.kitclaude/sellos` (fuera del proyecto): si alguien cambia `tareas.json` o sus comandos de verificación, `kit ejecutar` se niega a correr.
- La detección de typosquatting compara contra una lista de paquetes populares; no reemplaza una auditoría manual.
- Las pruebas simulan a Claude Code; antes de una corrida larga, prueba con una spec chica y topes bajos.

## Licencia

MIT
