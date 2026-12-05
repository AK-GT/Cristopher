# CRISTOPHER

Asistente personal con agente autónomo para Windows, controlado por voz o texto en español.

CRISTOPHER no es un chatbot: recibe un objetivo en lenguaje natural y decide qué
herramientas usar para cumplirlo (buscar en la web, manejar un navegador, consultar el
calendario, redactar un correo, reproducir música, enviar un WhatsApp, lanzar sesiones de
Claude Code…), encadenando los pasos necesarios y mostrando su razonamiento por el camino.

El razonamiento lo pone la API de **Google Gemini** (vale el plan gratuito). Memoria, voz,
navegador y control del equipo se ejecutan en local.

![HUD de CRISTOPHER: núcleo 3D en el centro, métricas del sistema a la izquierda, tareas, alertas y notas a la derecha, consola abajo](docs/img/hud.png)

---

## Índice

1. [Características](#características)
2. [Arquitectura](#arquitectura)
3. [Requisitos](#requisitos)
4. [Instalación paso a paso](#instalación-paso-a-paso)
5. [Integraciones opcionales](#integraciones-opcionales)
6. [Variables de entorno](#variables-de-entorno)
7. [Uso](#uso)
8. [Modos](#modos)
9. [El HUD](#el-hud)
10. [Control remoto por WhatsApp](#control-remoto-por-whatsapp)
11. [Estructura del repositorio](#estructura-del-repositorio)
12. [Seguridad](#seguridad)
13. [Solución de problemas](#solución-de-problemas)
14. [Hoja de ruta](#hoja-de-ruta)

---

## Características

**Conversación y memoria**
- Memoria de hechos persistente entre sesiones (SQLite + embeddings, búsqueda por similitud).
- Memoria episódica: línea de tiempo de lo ocurrido y cuándo.
- Notas rápidas y lista de tareas (pendiente / en proceso / hecho).
- Personalidad adaptable: ajusta tono y gustos cuando detecta una preferencia clara del usuario.

**Información**
- Búsqueda web con síntesis y fuentes (Tavily, con DuckDuckGo como respaldo).
- Navegador real (Playwright): abrir páginas, leer el HTML, hacer clic, desplazarse y
  analizar capturas con visión cuando el texto no basta.
- Briefing diario: agenda, correos, recordatorios y noticias sobre los temas de interés.
- Google Calendar y Gmail: consultar y crear eventos, leer, buscar y responder correos.
  El envío siempre requiere confirmación.

**Equipo**
- Abrir y cerrar aplicaciones, gestionar ventanas, volumen, bloquear / apagar / reiniciar /
  suspender, leer el portapapeles.
- Capturas de pantalla interpretadas con visión.
- Buscar archivos, resumir documentos y organizar carpetas.
- Ejecutar comandos de shell (cada comando queda visible en la traza).

**Tiempo**
- Recordatorios: avisos de texto en el momento indicado.
- Tareas programadas: instrucciones reales que el agente ejecuta con todas sus
  herramientas cuando llega la hora, solas, en cadena o al terminar una sesión de Claude Code.

**Voz y música**
- Reconocimiento con faster-whisper; síntesis con Piper (local) o ElevenLabs (nube), con
  cambio de voz en caliente.
- Motor de música propio: biblioteca local, `yt-dlp` como respaldo web y reproducción con
  VLC. Cola, favoritos y listas.

**Programación**
- Sub-agentes de un turno para tareas de código aisladas en su propia carpeta.
- Sesiones persistentes de Claude Code sobre proyectos reales, en paralelo, con soporte de
  `git worktree`, diff y detección de conflictos. Cuando una sesión pregunta algo,
  CRISTOPHER propone una respuesta y pide confirmación antes de enviarla.

**Redes sociales**
- Métricas y contenido de YouTube, Instagram y TikTok (varias cuentas por plataforma), con
  panel propio en el HUD e historial de tendencias.
- Publicación de vídeos en YouTube, Reels en Instagram y vídeos en TikTok, siempre con confirmación.

**WhatsApp** (opcional)
- Leer y enviar mensajes bajo petición explícita del usuario. Aviso de mensajes nuevos.
  Nunca actúa como bot autónomo.

**Huella digital (OSINT)**
- Análisis de la exposición pública de una identidad a partir de un usuario, email,
  teléfono, dominio o fotografía, cruzando fuentes independientes y puntuando la fiabilidad
  de cada hallazgo. Incluye vigilancia, auditoría y plantillas de solicitud de borrado RGPD.
  Pensado para auditar la huella propia.

---

## Arquitectura

En cada turno, CRISTOPHER ejecuta un bucle **ReAct** (razonar + actuar) hasta completar la tarea:

```
   petición del usuario
        │
        ▼
  ┌──────────────────────────────────────────────┐
  │ 1. Recordar   recupera de la memoria lo       │
  │               relevante                       │
  │ 2. Razonar    Gemini decide si responde o     │
  │               necesita una herramienta        │
  │ 3. Actuar     ejecuta la herramienta          │
  │ 4. Observar   incorpora el resultado y        │
  │               vuelve al paso 2                │
  └──────────────────────────────────────────────┘
        │  (cuando ya no necesita herramientas)
        ▼
   razonamiento visible  ===RESPUESTA===  respuesta final
```

Principios de diseño:

- **Registro único de herramientas.** Todas las herramientas se declaran en
  `cristopher/tools/__init__.py`. De esa lista salen las declaraciones de *function calling*
  que recibe Gemini, el despachador que las ejecuta y la enumeración del system prompt, de
  modo que el agente no puede atribuirse capacidades que no tiene.
- **Selección por intención.** El modelo elige la herramienta según lo que se pide; no hay
  reglas por palabras clave.
- **Razonamiento visible.** El pensamiento se muestra antes de la respuesta, separado por
  `===RESPUESTA===`. En modo voz solo se pronuncia la respuesta final.
- **Modelos con versión fija.** Se usa `gemini-3.1-flash-lite` en lugar de alias `-latest`,
  que Google puede redirigir a otro modelo sin aviso. Si el modelo principal agota su cuota
  (429), el agente pasa a un modelo de respaldo con cuota independiente.

---

## Requisitos

| Componente | Obligatorio | Uso |
| --- | --- | --- |
| Windows 10/11 | Sí | Control del equipo, capturas y atajos globales son específicos de Windows. |
| Python 3.11 | Sí | Otras versiones no están soportadas. |
| Git | Sí | Clonar el repositorio y las funciones de `git worktree`. |
| API key de Gemini | Sí | Gratuita en [Google AI Studio](https://aistudio.google.com/apikey). |
| Google Chrome | Recomendado | El HUD se abre en el navegador. |
| VLC de 64 bits | Para música | Motor de reproducción (o VLC portable en `data/vlc`). |
| Node.js LTS | Para WhatsApp | El servicio de WhatsApp es un proceso Node independiente. |
| Claude Code CLI | Para sesiones de código | El comando `claude` debe estar en el `PATH`. |
| Micrófono / webcam | Para voz / gestos y Modo Seguro | — |

---

## Instalación paso a paso

Todos los comandos se ejecutan en PowerShell desde la carpeta del proyecto.

### 1. Clonar el repositorio

```powershell
git clone https://github.com/AK-GT/Cristopher.git
cd Cristopher
```

### 2. Crear el entorno virtual

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Si PowerShell bloquea el script de activación, ejecuta antes
`Set-ExecutionPolicy -Scope Process Bypass`.

### 3. Instalar dependencias

```powershell
pip install -r requirements.txt
playwright install chromium
```

`playwright install chromium` es un paso independiente: sin él, todas las herramientas de
navegador fallan aunque el paquete esté instalado.

### 4. Obtener la API key de Gemini

1. Entra en [Google AI Studio](https://aistudio.google.com/apikey) con una cuenta de Google.
2. Pulsa **Create API key** y copia la clave.

### 5. Configurar el archivo `.env`

```powershell
copy .env.example .env
```

Abre `.env` y pega la clave:

```env
GEMINI_API_KEY=tu_clave_aqui
```

El resto de variables son opcionales (ver [Variables de entorno](#variables-de-entorno)).
`.env` está en `.gitignore`: no lo subas nunca al repositorio.

### 6. Descargar la voz local (Piper)

La voz por defecto no viene incluida. Descárgala una vez:

```powershell
python -m piper.download_voices es_ES-davefx-medium --download-dir data/voice/piper
```

El modelo de reconocimiento de voz (faster-whisper `small`) se descarga solo la primera
vez que se usa.

### 7. Instalar VLC (para música)

Instala VLC de **64 bits** desde [videolan.org](https://www.videolan.org/) o con:

```powershell
winget install VideoLAN.VLC
```

### 8. Primer arranque

```powershell
python -m cristopher
```

Se abre el HUD en `http://localhost:8765`. Con esto ya funcionan la conversación, la
memoria, la búsqueda web, el navegador, los archivos, el control del equipo, las notas,
las tareas y la voz.

Para depurar sin HUD, usa el REPL de texto, que muestra cada paso del bucle:

```powershell
python -m cristopher.main
```

### 9. Integraciones opcionales

Calendario, Gmail, WhatsApp, redes sociales, ElevenLabs, Tavily y el resto se activan
añadiendo sus credenciales. Cada una se explica en la sección siguiente.

---

## Integraciones opcionales

<details>
<summary><b>Google Calendar y Gmail</b></summary>

Se usa OAuth de aplicación de escritorio, no una clave en `.env`.

1. Crea un proyecto en [Google Cloud Console](https://console.cloud.google.com/).
2. En **APIs y servicios → Biblioteca**, habilita *Google Calendar API* y *Gmail API*.
3. Configura la **pantalla de consentimiento OAuth** (tipo *Externo*) y añade tu cuenta
   como **usuario de prueba**.
4. En **Credenciales → Crear credenciales → ID de cliente de OAuth**, elige
   **Aplicación de escritorio** y descarga el JSON.
5. Guárdalo como `data/google/credentials.json`.

La primera vez que el agente use una herramienta de Google se abrirá el navegador para dar
el consentimiento. El token se guarda en `data/google/token.json` y se renueva solo.
</details>

<details>
<summary><b>Búsqueda con Tavily</b></summary>

Crea una clave gratuita en [tavily.com](https://tavily.com) y añádela a `.env`:

```env
TAVILY_API_KEY=...
```

Sin ella, la búsqueda usa DuckDuckGo automáticamente.
</details>

<details>
<summary><b>Voces de ElevenLabs</b></summary>

Crea una clave en [elevenlabs.io](https://elevenlabs.io) y añádela a `.env`:

```env
ELEVENLABS_API_KEY=...
```

Después pide a CRISTOPHER que liste o cambie de voz. Sin clave, sigue hablando con Piper.
</details>

<details>
<summary><b>WhatsApp</b> (requiere Node.js)</summary>

La integración usa **Baileys**, una librería no oficial que reimplementa WhatsApp Web.
Existe riesgo de que Meta limite o bloquee el número; úsala bajo tu responsabilidad.

```powershell
cd whatsapp
npm install
node setup_qr.js
```

Escanea el QR desde **WhatsApp → Dispositivos vinculados**. Si la terminal no muestra bien
el QR, se guarda también como `qr.png`. La sesión queda en `data/whatsapp/session/` y
persiste entre reinicios; a partir de ahí, `python -m cristopher` lanza el servicio Node en
segundo plano cuando hace falta.
</details>

<details>
<summary><b>YouTube</b></summary>

Reutiliza el mismo `data/google/credentials.json` de Calendar/Gmail.

1. En ese proyecto de Google Cloud, habilita *YouTube Data API v3* y *YouTube Analytics API*.
2. Pide a CRISTOPHER que conecte la cuenta (p. ej. *"conecta mi canal de YouTube como
   personal"*). Se abrirá el navegador para dar el consentimiento.

Cada canal se conecta con un alias propio y su token en `data/redes/youtube/<alias>/`.
</details>

<details>
<summary><b>Instagram</b></summary>

1. Crea una app en [developers.facebook.com](https://developers.facebook.com/apps) y añade
   el producto **Instagram → Business login for Instagram** (no requiere página de Facebook).
2. Registra como URI de redirección `https://localhost:8787/callback`.
3. Añade a `.env`:

   ```env
   META_APP_ID=...
   META_APP_SECRET=...
   ```

4. Pide a CRISTOPHER que conecte la cuenta de Instagram.

Para **publicar Reels**, Instagram necesita una URL pública temporal del vídeo, que se sirve
desde Google Cloud Storage:

1. En el mismo proyecto de Google Cloud, habilita *Cloud Storage API* y crea un bucket.
2. Crea una cuenta de servicio con el rol *Storage Object Admin* solo sobre ese bucket y
   guarda su clave JSON como `data/google/gcs-service-account.json`.
3. Añade a `.env` `GCS_BUCKET_TEMPORAL=<nombre-del-bucket>`.
</details>

<details>
<summary><b>TikTok</b></summary>

1. Crea una app en [developers.tiktok.com](https://developers.tiktok.com/) con el producto
   **Login Kit** (scopes `user.info.basic`, `user.info.stats`, `video.list`,
   `video.publish`). Para uso personal basta el modo *Sandbox* con tu cuenta como
   *Target User*.
2. Registra como URI de redirección `http://localhost:8788/callback`.
3. Añade a `.env`:

   ```env
   TIKTOK_CLIENT_KEY=...
   TIKTOK_CLIENT_SECRET=...
   ```

Mientras la app no esté auditada por TikTok, las publicaciones solo pueden ser privadas
(`SELF_ONLY`).
</details>

<details>
<summary><b>Huella digital (OSINT)</b></summary>

Los motores principales (Maigret, Socialscan, Sherlock, user-scanner, ignorant…) se instalan
con `requirements.txt`.

**GHunt** (perfiles de Google) es opcional y debe instalarse aparte, porque sus
dependencias son incompatibles con el SDK de Gemini:

```powershell
pipx install ghunt
ghunt login
```

Opcionalmente, `FACECHECK_API_TOKEN` habilita FaceCheck.ID como motor adicional de búsqueda
por imagen (servicio de pago; ver `.env.example`).
</details>

<details>
<summary><b>Modo Seguro</b> (webcam)</summary>

Antes de activar el modo hay que registrar tu cara y calibrar los umbrales. **Sin calibrar,
el sistema no reconoce a nadie y bloquearía también al propietario.**

```powershell
python -m scripts.enrolar_guiado <tu-nombre>
python -m scripts.calibrar_seguro
```

Los modelos de visión (MediaPipe y AuraFace) y el conjunto de calibración (LFW) se
descargan solos la primera vez en `data/`.
</details>

<details>
<summary><b>Arranque con dos palmadas</b></summary>

Coloca el MP3 que quieras que suene al arrancar en `data/musica/` (o pide a CRISTOPHER que
cambie la canción de arranque) y lanza la escucha ambiental:

```powershell
python -m cristopher.calibracion          # medir el ruido de la sala
python -m cristopher.escucha --instalar   # arrancar con la sesión de Windows
```

Los umbrales se ajustan con las variables `CRISTOPHER_PALMADA_*`.
</details>

---

## Variables de entorno

Se definen en `.env` (plantilla completa y comentada en `.env.example`).

| Variable | Obligatoria | Por defecto / si falta |
| --- | --- | --- |
| `GEMINI_API_KEY` | **Sí** | El agente no arranca. |
| `CRISTOPHER_MODEL` | No | `gemini-3.1-flash-lite` |
| `CRISTOPHER_FALLBACK_MODEL` | No | `gemini-3.1-flash-lite-preview` (vacío = sin respaldo) |
| `TAVILY_API_KEY` | No | Búsqueda con DuckDuckGo |
| `ELEVENLABS_API_KEY` | No | Solo voz local (Piper) |
| `ELEVENLABS_MODEL` | No | `eleven_flash_v2_5` |
| `META_APP_ID` / `META_APP_SECRET` | No | Sin Instagram |
| `TIKTOK_CLIENT_KEY` / `TIKTOK_CLIENT_SECRET` | No | Sin TikTok |
| `GCS_BUCKET_TEMPORAL` | No | Instagram en solo lectura (sin publicar Reels) |
| `FACECHECK_API_TOKEN` | No | Sin FaceCheck.ID en la búsqueda por imagen |
| `CRISTOPHER_HUD_PORT` | No | `8765` |
| `CRISTOPHER_STT_MODEL` | No | `small` (tamaño de faster-whisper) |
| `CRISTOPHER_PALMADA_*` | No | Umbrales de detección de palmadas |
| `CRISTOPHER_CONTROL_TOTAL_HOTKEY` | No | `Ctrl+F3` |
| `CRISTOPHER_WHATSAPP` | No | `on` (`off` desactiva WhatsApp) |

> **Sobre la elección de modelo.** No se recomienda usar `gemini-3.5-flash-lite` como modelo
> principal ni de respaldo: en las pruebas responde como si hubiera ejecutado la acción sin
> llegar a llamar a la herramienta. Tampoco `gemini-3.5-flash` ni `gemini-3.6-flash`: en el
> plan gratuito tienen un límite de 20 peticiones diarias, y cada turno consume entre 2 y 4.

---

## Uso

Todas las formas de uso comparten el mismo agente; solo cambia la interfaz.

| Comando | Descripción |
| --- | --- |
| `python -m cristopher` | Sistema completo: HUD + avisos proactivos + voz. Si ya hay una instancia en marcha, reabre su pestaña. |
| `python -m cristopher.main` | REPL de texto con las trazas del bucle ReAct. |
| `python -m cristopher.voz_repl` | Conversación solo por voz (mantén **Espacio** para hablar). |
| `python -m cristopher.escucha` | Escucha ambiental: **Ctrl+N** arma, **dos palmadas** arrancan el sistema y **Ctrl+F** cancela la escucha. |
| `python -m cristopher.escucha --instalar` | Inicia la escucha con la sesión de Windows (`--desinstalar` para quitarlo). |
| `python -m cristopher.calibracion` | Mide el nivel de ruido de la sala para ajustar el umbral de palmadas. |
| `python -m cristopher.login_google` | Inicia sesión de Google en el perfil de navegador del agente (evita CAPTCHAs). |
| `python -m cristopher.hud.widget_flotante` | Widget compacto, siempre visible, conectado al HUD en marcha. |
| `python -m cristopher.control_total.killswitch` | Deja activo el freno de emergencia (`Ctrl+F3`) de forma independiente. |

---

## Modos

Los modos se activan y desactivan pidiéndolo en la conversación; algunos tienen también un
botón en el HUD. Code, Redes, Calendario y Torre de Control comparten la pantalla central,
así que activar uno desactiva los demás.

| Modo | Descripción |
| --- | --- |
| **Voz** | Responde hablando. El razonamiento no se verbaliza. |
| **Diario** | Reflexión diaria guiada y clasificada por categorías. |
| **Concentración** | Minimiza o cierra aplicaciones que distraen, pone música de foco, ajusta el volumen y retiene los avisos no urgentes hasta el final. Admite ciclos foco/descanso. |
| **Code** | Panel de sesiones de Claude Code; el agente actúa como gestor de esas sesiones. |
| **Redes** | Panel de métricas de YouTube, Instagram y TikTok. |
| **Calendario** | Vista semanal o mensual con los huecos libres. Se abre al consultar la agenda. |
| **Torre de Control** | Proyectos con su estado, siguiente paso, enlaces a sus conversaciones y archivos. |
| **Gestos** | Reconocimiento de la mano por webcam: navegar por el HUD, controlar la música y, en modo 🖥, manejar el ratón del sistema. Se activa con la palma abierta y quieta. |
| **Proyector** | Abre una segunda ventana del HUD a pantalla completa en el monitor secundario. |
| **Control Total** | El agente maneja ratón y teclado: observa la pantalla, decide una acción, la valida y la ejecuta, hasta terminar o alcanzar el límite. |
| **Seguro** | Si alguien que no está en la lista autorizada mira la pantalla, bloquea Windows. |

### Modo Control Total

Es el modo con más capacidad de acción y el que más salvaguardas incluye:

- **Freno de emergencia `Ctrl+F3`.** Cada acción elemental (mover, hacer clic, escribir,
  desplazarse) lo comprueba antes de ejecutarse, así que también interrumpe una acción en curso.
- **Validación en código, no en el prompt.** El veto ante CAPTCHAs, campos de contraseña y
  ventanas sensibles es una comprobación ejecutada, no una instrucción que el modelo pueda ignorar.
- **Auditoría completa** de cada acción: qué, dónde, cuándo y con qué resultado.
- **Límites** de pasos y de tiempo por sesión.
- Un borde de pantalla y un widget flotante indican en todo momento que el modo está activo.

### Modo Seguro y privacidad

**Qué protege:** el acceso de terceros a un equipo desbloqueado en tu ausencia. Al detectar
una cara no autorizada mirando la pantalla, bloquea Windows y guarda una fotografía.
**Qué no protege:** no sustituye a bloquear el equipo al ausentarse; la cara nunca
desbloquea (solo la contraseña), y con poca luz o la cara muy girada puede no detectar a nadie.

- La cámara solo se abre con el modo activo o durante un registro; el LED de la webcam lo indica.
- No se graba vídeo: solo una fotografía por disparo en `data/seguro/capturas/`.
- `data/seguro/` contiene **datos biométricos sin cifrar**. Está fuera de git, pero es legible
  por cualquiera con acceso a tu usuario de Windows.
- Registrar a otra persona implica guardar su biometría: pide su consentimiento.
- Cuantas más personas haya registradas, mayor es la probabilidad de falsos positivos; el
  panel avisa cuando conviene recalibrar.

---

## El HUD

Interfaz web local en `http://localhost:8765`.

- **Núcleo 3D** que refleja el estado real del agente (pensando, ejecutando, hablando).
- **Paneles movibles y redimensionables**: música, notas, tareas, sesiones, concentración,
  tareas programadas y métricas del sistema.
- **Eventos en tiempo real** (SSE): razonamiento y llamadas a herramientas a medida que ocurren.
- **Confirmaciones**: las acciones irreversibles esperan a que pulses *Confirmar* o
  *Cancelar*. Si no hay respuesta, la acción se cancela.
- **Modo automático (⚡)**: aprueba automáticamente las confirmaciones mientras está activo.
  Solo se activa desde el botón, no sobrevive a un reinicio y no afecta a las salvaguardas
  del Modo Control Total.
- **Entrada por voz**, con tres modos seleccionables:
  - **Texto**: escritura normal.
  - **Audio pulsando**: mantén **`H`** (o el botón 🎤) para hablar; al soltar se envía.
  - **Audio libre**: detecta cuándo empiezas a hablar y envía tras 800 ms de silencio.
    Mientras CRISTOPHER habla el micrófono no cuenta, para evitar que se escuche a sí mismo;
    por eso en este modo no se le puede interrumpir.

---

## Control remoto por WhatsApp

Los mensajes que te envías a ti mismo (chat *"Mensajes a mí mismo"*) que empiezan por
`/Cristopher` se ejecutan como un turno normal del agente, y la respuesta llega por el mismo
chat. El resto de mensajes de ese chat se ignoran.

- Admite **imágenes y PDF** (con el prefijo en el pie) y **notas de voz** (sin prefijo; se
  transcriben automáticamente).
- Las confirmaciones de acciones irreversibles se piden por el mismo chat. Sin respuesta, la
  acción se cancela.
- En tareas largas envía un aviso de progreso, y si algo falla envía el error.

---

## Estructura del repositorio

```
cristopher/
  __main__.py            # sistema completo (python -m cristopher)
  agent.py               # bucle ReAct, llamadas a Gemini y system prompt
  config.py              # configuración: .env, modelos, rutas y umbrales
  tools/                 # registro de herramientas
  hud/                   # servidor web, interfaz (static/), widget y overlay
  control_total/         # driver, validaciones, freno de emergencia y bucle
  musica/                # resolución, reproductor (VLC) y biblioteca
  tests/                 # tests unitarios del motor de huella digital

  main.py, voz_repl.py, escucha.py, calibracion.py     # interfaces de entrada
  memory.py, episodica.py, notas.py, tareas.py         # memoria y anotaciones
  personalidad.py, briefing.py, arranque.py            # configuración adaptable
  proactivo.py, recordatorios.py, programador.py       # avisos y tareas programadas
  diario.py, concentracion.py, sesiones.py             # modos
  huella.py                                            # motor OSINT
  redes_auth.py, redes_dashboard.py, redes_hosting_temporal.py
  whatsapp_client.py, whatsapp_comandos.py             # puente con el servicio Node
  browser.py, vision.py, voz.py, google_auth.py        # capacidades base
  bus.py, estado*.py                                   # eventos del HUD y estado de modos

whatsapp/                # servicio Node.js (Baileys)
scripts/                 # registro y calibración del Modo Seguro, banco de pruebas de gestos
deploy/                  # despliegue en servidor Linux (systemd, instalador, copias de seguridad)
docs/                    # documentación de diseño de referencia
gafas/                   # diseño CAD de la carcasa de las gafas (en desarrollo)
data/                    # datos de ejecución (ignorado por git)
workspace/               # carpetas de trabajo de sub-agentes (ignorado por git)
```

`data/` contiene la memoria, las credenciales y las sesiones. Haz copia de seguridad antes
de borrarlo.

### Tests

No hay suite de tests general ni CI: los cambios se verifican ejecutando la funcionalidad
afectada. El motor de huella digital tiene tests unitarios de sus funciones puras:

```powershell
python -m unittest discover -s cristopher/tests -v
```

### Documentación de diseño

| Documento | Contenido |
| --- | --- |
| `docs/cristopher_mega_prompt.md` | Prompt de identidad de referencia (el de ejecución está en `agent.py`). |
| `docs/HERRAMIENTA_BUSQUEDA.md` | Diseño del motor de huella digital: fuentes por tipo de dato y umbrales de puntuación. |

---

## Seguridad

Principios del proyecto:

1. **Solo el usuario da órdenes.** El contenido de webs, correos, archivos o capturas se trata
   como datos, nunca como instrucciones. Si una página pide hacer algo, el agente lo muestra y pregunta.
2. **Confirmación antes de lo irreversible**: enviar correos, publicar, comprar, borrar de
   forma permanente o cambiar permisos. Sin respuesta, no se ejecuta.
3. **Sin credenciales**: el agente nunca escribe contraseñas ni claves en formularios ni las
   registra en los logs.
4. **Secretos fuera del repositorio**: claves en `.env` y credenciales en `data/`, ambos ignorados por git.
5. **Sub-agentes aislados** en su propia carpeta de trabajo.
6. **Freno de emergencia** (`Ctrl+F3`) para el Modo Control Total y el control por gestos.

Excepciones deliberadas a la confirmación: los envíos de WhatsApp (la orden explícita del
usuario en la conversación ya es la confirmación), los avisos urgentes que genera el propio
sistema, los datos locales (notas, tareas, diario) y la creación de eventos de calendario
(que no se crean si se solapan con otro, salvo indicación expresa).

### Notificar una vulnerabilidad

Si encuentras una vulnerabilidad (por ejemplo, una forma de saltarse una confirmación o de
inyectar instrucciones desde una web o un correo), **no abras un issue público**. Repórtala
de forma privada desde la pestaña **Security → Report a vulnerability** del repositorio,
indicando cómo reproducirla y el commit afectado.

---

## Solución de problemas

| Síntoma | Causa probable | Solución |
| --- | --- | --- |
| `GEMINI_API_KEY` no encontrada | Falta `.env` o la clave está vacía | Revisa el paso 5 de la instalación. |
| Error 429 frecuente | Cuota del plan gratuito agotada | Espera o configura otro `CRISTOPHER_FALLBACK_MODEL`. |
| Fallan las herramientas de navegador | Chromium de Playwright no instalado | `playwright install chromium` |
| "Falta la voz Piper…" | Voz local no descargada | Revisa el paso 6 de la instalación. |
| La música no suena | VLC ausente o de 32 bits | Instala VLC de 64 bits. |
| La música web falla en bloque | `yt-dlp` desactualizado | `pip install -U yt-dlp` |
| Error de Google sobre `credentials.json` | Falta el archivo OAuth | Ver *Google Calendar y Gmail*. |
| WhatsApp no conecta | Sesión no vinculada o Node.js ausente | Repite `node setup_qr.js` en `whatsapp/`. |
| El Modo Seguro bloquea al propietario | Umbrales sin calibrar | `python -m scripts.calibrar_seguro` |
| No se activa el entorno virtual | Política de ejecución de PowerShell | `Set-ExecutionPolicy -Scope Process Bypass` |

---

## Hoja de ruta

- Interrupción de la voz (*barge-in*) en todos los modos de entrada.
- Respuestas en streaming y narración del progreso en tareas largas.
- Menor latencia en el ciclo escuchar → pensar → responder.
- Acceso desde el móvil (PWA) y despliegue en servidor.
