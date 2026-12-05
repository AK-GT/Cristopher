"""Configuración central de CRISTOPHER.

Carga el entorno desde .env y expone la clave y el modelo. Falla de forma
explícita si falta la clave (esencia §1: "fallos explícitos", nunca fingir éxito).
El secreto vive SOLO en el entorno, jamás en el código (build prompt §0/§9).
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Raíz del proyecto = carpeta que contiene el paquete `cristopher`.
ROOT = Path(__file__).resolve().parent.parent

# Carga .env de la raíz si existe (no pisa variables ya definidas en el sistema).
load_dotenv(ROOT / ".env")

# Modelo del cerebro. VERSIÓN EXPLÍCITA a propósito, NO un alias `-latest`: el alias
# lo mueve Google sin avisar y eso ya nos cambió el cerebro por debajo, a peor —
# `gemini-flash-latest` pasó a resolver a gemini-3.6-flash (modelo de razonamiento,
# 5 req/min en free tier, ~3s por paso del bucle) y `gemini-flash-lite-latest` a
# gemini-3.5-flash-lite, que directamente FINGE el éxito (ver FALLBACK_MODEL abajo).
# El precio de fijar versión es un 404 el día que Google la retire: es un fallo
# ruidoso y trivial de arreglar, muy preferible a una degradación silenciosa.
#
# gemini-3.1-flash-lite, medido contra las 146 herramientas del registro con un test
# de enrutado de 10 casos reales: 9/10 aciertos, mediana 0,86s y CERO tokens de
# pensamiento — frente a 2,98s del anterior principal. Sin pasada de razonamiento no
# hay nada que recortar para ir rápido en lo sencillo, y su cuota por minuto es
# holgada, así que un turno ReAct de varios pasos deja de provocar 429.
# Sobrescribible con la variable de entorno CRISTOPHER_MODEL.
MODEL = os.getenv("CRISTOPHER_MODEL", "gemini-3.1-flash-lite")

# Cerebro de respaldo: si el principal agota su cuota (429), CRISTOPHER cae a este y
# sigue funcionando (§8 "degrada con elegancia"). Debe ser OTRO modelo Gemini que
# soporte function calling + system_instruction + visión (la misma config del bucle se
# reutiliza tal cual): un modelo sin FC — p. ej. Gemma — la rechazaría con 400. Poner
# "" para desactivarlo.
#
# NUNCA gemini-3.5-flash-lite (ni el alias gemini-flash-lite-latest, que hoy resuelve
# ahí): verificado con la config real del bucle, ante "apunta que tengo que comprar
# pan" o "pon música de los Beatles" NO llama a ninguna herramienta y responde
# "Anotado, señor" / "Pongo a los Beatles a sonar". No apunta nada ni suena nada:
# finge el éxito, que es justo lo que prohíbe la esencia §1. Enrutado medido: 3/10.
#
# Y NUNCA gemini-3.5-flash ni gemini-3.6-flash pese a que ambos enrutan bien: en el
# free tier tienen **20 peticiones AL DÍA** (verificado leyendo el quotaValue del
# propio 429). Un turno ReAct con herramientas gasta de 2 a 4, así que se agotan en
# media docena de turnos. Regla aprendida a base de fallo: al elegir modelo hay que
# medir la CUOTA, no solo la latencia y el enrutado — en este free tier las cuotas
# generosas están en la gama `flash-lite`, no en la `flash`.
#
# gemini-3.1-flash-lite-preview: enrutado 4/4 con la config real, ~0,8s, y cuota
# propia de 15 req/min sin tope diario a la vista. Es un modelo DISTINTO del
# principal, así que tiene su PROPIO cubo de cuota: cuando el principal choca con su
# límite por minuto, cambiar aquí sale gratis y al instante, sin esperar ni bajar de
# calidad (es el mismo modelo de la familia del principal).
FALLBACK_MODEL = os.getenv("CRISTOPHER_FALLBACK_MODEL", "gemini-3.1-flash-lite-preview")

# Cerebro de EMERGENCIA: solo cuando principal y respaldo dan 500/503 (Google satura la
# gama flash-lite entera; medido el 16/10/2026: 3.1-lite, 3.1-lite-preview y 3.5-lite
# en 503 durante minutos mientras la gama flash respondía en 2-3s). Nunca ante un 429:
# sus 20 peticiones AL DÍA (ver arriba) no sirven como respaldo diario, pero bastan para
# aguantar una caída de unos pocos turnos con un modelo que enruta bien. "" lo desactiva.
EMERGENCY_MODEL = os.getenv("CRISTOPHER_EMERGENCY_MODEL", "gemini-3.5-flash")

# Modo de salida: "texto" (REPL) o "voz" (Fase 6). En voz, el pensamiento intermedio
# NO se verbaliza: solo se habla la respuesta final. El flag deja esto preparado.
MODO_SALIDA = os.getenv("CRISTOPHER_MODO_SALIDA", "texto").strip().lower()
MOSTRAR_PENSAMIENTO = MODO_SALIDA != "voz"

# Modo servidor (plan "Cristopher en la nube", fase A): el mismo código, sin nada de escritorio, para correr
# en un VPS sin pantalla ni altavoz. Filtra las tools de PC (tools/__init__.py), no
# arranca Chrome/kill-switch/cámara (hud/__main__.py) y pide las confirmaciones §9 por
# WhatsApp "Note to self", porque no hay HUD donde pinchar.
MODO_SERVIDOR = os.getenv("CRISTOPHER_MODO", "").strip().lower() == "servidor"

# Directorio de trabajo donde CRISTOPHER clona repos / crea archivos temporales.
WORKSPACE = ROOT / "workspace"

# Almacén local de memoria persistente (SQLite). No se versiona (.gitignore).
DATA = ROOT / "data"

# Carpeta donde cada sub-agente delegado trabaja aislado (bajo workspace/).
SUBAGENTS = WORKSPACE / "subagents"
# Timeout amplio: las tareas de código delegadas pueden tardar.
SUBAGENT_TIMEOUT = 600

# Timeout del modo "análisis de proyecto" (delegate.py::analizar_proyecto): explorar
# un proyecto real de punta a punta tarda más que una tarea acotada.
PROJECT_ANALYSIS_TIMEOUT = 900

# --- Gestor de sesiones vivas de Claude Code (sesiones.py, Fase 1) -----------
SESION_TRANSCRIPT_MAXLEN = 300  # tope de entradas de transcript por sesión
SESION_STOP_TIMEOUT = 5         # s de espera tras terminate() antes de kill()
# Cuánto tiempo sin actividad en estado 'trabajando' se considera "colgada" (modo
# code, Fase 3 de Cristopher Code) — mismo orden de magnitud que SUBAGENT_TIMEOUT.
SESION_COLGADA_SEGUNDOS = 600

# --- Fase 4a: tipo de sesión, modelo y vigilancia de contexto ----------------
# permission-mode de las sesiones tipo "chat" (idear/conversar, sin proyecto real).
# Verificado real en Paso 0: "plan" dispara el flujo completo de Plan Mode (escribe
# un .md en ~/.claude/plans y llama a ExitPlanMode, que falla en headless) — NO
# sirve. "dontAsk" deniega cada tool call arriesgada con un mensaje claro, sin
# colgarse (no hay TTY) y sin tocar disco: es el que de verdad cumple "sin tocar
# disco" del diseño. Las sesiones tipo "code" siguen en bypassPermissions (Fase 1-3).
SESION_CHAT_PERMISSION_MODE = "dontAsk"
# Umbral de aviso proactivo de contexto alto (0-1). Regla del propio diseño: parar
# sobre el ~75% de contexto da mejor calidad que exprimir al 90%. El tamaño real de
# la ventana de contexto NO se hardcodea aquí: se lee del propio evento `result`
# (modelUsage.<modelo>.contextWindow), que la API ya reporta con exactitud.
SESION_CONTEXTO_AVISO_PCT = 0.75

# --- Fase 4b: modo discusión entre sesiones ----------------------------------
# Tope de espera de GestorSesiones.discutir() por cada turno bloqueante (sesión
# crítica respondiendo, o sesión A revisando la crítica). Mismo orden de magnitud
# que SUBAGENT_TIMEOUT: si se agota, es un fallo explícito (§1), no un cuelgue.
SESION_DISCUSION_TIMEOUT = 300

# --- Fase 4: integraciones Google + búsqueda de élite ------------------------
# Credenciales OAuth y token persistente (bajo data/, gitignored; §9).
GOOGLE_DIR = DATA / "google"
GOOGLE_CREDENTIALS = GOOGLE_DIR / "credentials.json"  # lo descarga el usuario
GOOGLE_TOKEN = GOOGLE_DIR / "token.json"              # se genera en el consentimiento

# Scopes: Calendar en lectura/escritura de eventos (gateado por confirmación) +
# Gmail en lectura + envío de correo (gateado por confirmación) + gmail.modify
# (necesario para marcar_leido: cambiar etiquetas no lo cubre readonly ni send).
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
]

# Búsqueda de élite (opcional). Sin ella, la búsqueda cae a DuckDuckGo.
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()

# --- Redes sociales (redes_auth.py), Fase 1: YouTube -------------------------
# Almacén multi-cuenta: cada plataforma guarda tokens en su propia subcarpeta,
# indexados por alias en un único índice JSON (gitignored, mismo patrón que
# personalidad.json / briefing.json).
REDES_DIR = DATA / "redes"
REDES_CUENTAS = REDES_DIR / "cuentas.json"    # índice: plataforma -> [cuentas]
YOUTUBE_TOKENS_DIR = REDES_DIR / "youtube"    # cada alias: youtube/<alias>/token.json

# YouTube reutiliza el MISMO credentials.json de Google (GOOGLE_CREDENTIALS) — mismo
# proyecto de Google Cloud que Calendar/Gmail — pero con su PROPIO scope list, en
# tokens SEPARADOS por alias (multi-cuenta real: cada alias puede ser una cuenta de
# Google distinta). Deliberadamente NO se añade a GOOGLE_SCOPES: forzaría
# re-consentimiento del token único de Calendar/Gmail sin ninguna ventaja, y acoplaría
# un flujo multi-cuenta a uno de una sola cuenta (google_auth.py).
YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
]

# --- Redes sociales, Fase 2: Instagram ("Instagram API with Instagram Login",
# Business Login — SIN página de Facebook vinculada, verificado en la
# documentación de Meta, ago 2026: mejora sobre el diseño original del plan de
# redes, que asumía el flujo clásico vía graph.facebook.com + página) ----
INSTAGRAM_TOKENS_DIR = REDES_DIR / "instagram"    # cada alias: instagram/<alias>/token.json
META_APP_ID = os.getenv("META_APP_ID", "").strip()
META_APP_SECRET = os.getenv("META_APP_SECRET", "").strip()
INSTAGRAM_SCOPES = (
    "instagram_business_basic,instagram_business_manage_insights,"
    "instagram_business_content_publish"
)
INSTAGRAM_REDIRECT_PORT = int(os.getenv("CRISTOPHER_INSTAGRAM_REDIRECT_PORT", "8787"))
# HTTPS, no HTTP: verificado con un fallo real en el panel de Meta ("Error al
# guardar los URI de redireccionamiento") — Business Login for Instagram exige
# HTTPS incluso para localhost. El servidor local de conectar_cuenta_instagram
# usa un certificado autofirmado para poder recibir esta redirección (ver
# redes_auth.py::_generar_cert_local).
INSTAGRAM_REDIRECT_URI = f"https://localhost:{INSTAGRAM_REDIRECT_PORT}/callback"
INSTAGRAM_GRAPH_VERSION = "v21.0"  # bump aquí si Meta lo deprecia
# Margen antes de que caduque (60 días) para intentar refresco silencioso del token.
INSTAGRAM_REFRESH_MARGIN_SEGUNDOS = 5 * 24 * 3600

# --- Redes sociales, Fase 3: TikTok (Login Kit + Display API) ----------------
TIKTOK_TOKENS_DIR = REDES_DIR / "tiktok"      # cada alias: tiktok/<alias>/token.json
TIKTOK_CLIENT_KEY = os.getenv("TIKTOK_CLIENT_KEY", "").strip()
TIKTOK_CLIENT_SECRET = os.getenv("TIKTOK_CLIENT_SECRET", "").strip()
TIKTOK_SCOPES = "user.info.basic,user.info.stats,video.list,video.publish"
TIKTOK_REDIRECT_PORT = int(os.getenv("CRISTOPHER_TIKTOK_REDIRECT_PORT", "8788"))
TIKTOK_REDIRECT_URI = f"http://localhost:{TIKTOK_REDIRECT_PORT}/callback"
# access_token dura solo 24h (mucho más corto que Instagram): margen amplio para
# refrescar en cuanto quede poco, no solo al borde de caducar.
TIKTOK_REFRESH_MARGIN_SEGUNDOS = 30 * 60

# --- Redes sociales, fase de publicación (subida): YouTube/Instagram/TikTok --
# (deliberadamente NO "Fase 4" — ese número ya lo usan Google Calendar/Gmail y
# Modo Control Total en este repo, ver CLAUDE.md)
#
# Instagram Content Publishing exige un video_url público que Meta descargue;
# YouTube (resumable upload) y TikTok (FILE_UPLOAD de bytes) no lo necesitan.
# Se usa Cloud Storage del MISMO proyecto GCP que ya usa Calendar/Gmail/YouTube,
# con una service account propia (no el OAuth interactivo de usuario) y signed
# URLs en vez de objetos públicos — ver cristopher/redes_hosting_temporal.py.
INSTAGRAM_PUBLISH_POLL_INTERVAL_SEGUNDOS = 5        # arranque del backoff
INSTAGRAM_PUBLISH_POLL_MAX_INTERVALO_SEGUNDOS = 30  # tope del backoff
INSTAGRAM_PUBLISH_POLL_TIMEOUT_SEGUNDOS = 600       # 10 min tope total de espera

TIKTOK_PUBLISH_POLL_INTERVAL_SEGUNDOS = 3
TIKTOK_PUBLISH_POLL_TIMEOUT_SEGUNDOS = 300
TIKTOK_UPLOAD_CHUNK_SIZE_BYTES = 10 * 1024 * 1024  # 10MB; dentro del rango 5-64MB de la API

GCS_BUCKET_TEMPORAL = os.getenv("GCS_BUCKET_TEMPORAL", "").strip()
GCS_SERVICE_ACCOUNT_JSON = GOOGLE_DIR / "gcs-service-account.json"  # gitignored vía data/
GCS_SIGNED_URL_EXPIRACION_SEGUNDOS = 30 * 60

# --- Fase 8: HUD -------------------------------------------------------------
HUD_PORT = int(os.getenv("CRISTOPHER_HUD_PORT", "8765"))
# HUD en el proyector (proyector.py): nº del monitor SECUNDARIO donde abrirlo (1 = el primero
# que no sea el principal). Solo cambia si hay más de un monitor extra.
PROYECTOR_MONITOR = int(os.getenv("CRISTOPHER_PROYECTOR_MONITOR", "1"))
# Imágenes adjuntadas por /enviar_media, guardadas en disco (gitignored, dentro de
# DATA) para que el modelo pueda darle su ruta a tools que necesitan un archivo real
# (p. ej. huella_buscar_cara) — los bytes solos no bastan para esas tools.
HUD_UPLOADS_DIR = DATA / "hud" / "uploads"
# Botón de reinicio total (⚙ del HUD): log del proceso puente que espera a que este
# proceso suelte el puerto antes de relanzar `python -m cristopher` (ver
# hud/__main__.py::_reiniciar_total).
REINICIO_LOG = DATA / "reinicio.log"

# --- Fase 7: proactividad ----------------------------------------------------
PROACTIVO_DB = DATA / "proactivo.db"          # recordatorios + dedup de avisos
POLL_SEGUNDOS = int(os.getenv("CRISTOPHER_POLL", "60"))   # cada cuánto revisa el demonio
LEAD_MINUTOS = int(os.getenv("CRISTOPHER_LEAD", "15"))    # antelación para avisar de eventos
# Hora local (0-23) a partir de la que avisa si el usuario no ha hecho su diario de hoy.
DIARIO_HORA_AVISO = int(os.getenv("CRISTOPHER_DIARIO_HORA", "20"))
# Mini-modelo que clasifica la prioridad (1-3) de cada aviso. Fallback: FALLBACK_MODEL.
# Versión explícita por el mismo motivo que MODEL (los alias derivan solos). Aquí SÍ
# vale gemini-3.5-flash-lite pese a lo dicho arriba: sus tres usos en proactivo.py son
# de solo texto (clasificar un dígito, redactar una propuesta, resumir una sesión) y
# nunca declaran `tools`, así que el fallo de fingir la llamada a una herramienta no
# puede darse. Y a propósito NO es el mismo modelo que MODEL: el demonio proactivo
# consulta cada POLL_SEGUNDOS, y compartir modelo le comería la cuota al cerebro.
CLASSIFIER_MODEL = os.getenv("CRISTOPHER_CLASSIFIER_MODEL", "gemini-3.5-flash-lite")
GMAIL_QUERY_PROACTIVO = os.getenv("CRISTOPHER_GMAIL_QUERY", "is:unread")

# Correo de destino para avisos urgentes (nivel 3) que deben llegar aunque no estés
# delante del PC ni escuchando la voz. Reutiliza las credenciales Gmail ya autorizadas
# (Fase 4). Sin esta variable, el demonio sigue avisando solo por terminal+voz como
# hasta ahora (degrada con elegancia, igual que TAVILY_API_KEY).
NOTIFICAR_EMAIL_TO = os.getenv("CRISTOPHER_NOTIFICAR_EMAIL", "").strip()

# --- Fase 6: voz -------------------------------------------------------------
VOICE_DIR = DATA / "voice"
WHISPER_DIR = VOICE_DIR / "whisper"          # caché del modelo faster-whisper
STT_MODEL = os.getenv("CRISTOPHER_STT_MODEL", "small")  # tamaño de faster-whisper
STT_LANG = "es"
# Dónde corre faster-whisper: "auto" (GPU si se puede, si no CPU), "cuda" o "cpu".
# Medido en esta máquina con el modelo `small`: CPU int8 tarda ~1,5 s en transcribir
# 3,3 s de audio (y NO escala con cpu_threads: 4/8/16 dan lo mismo), mientras que la
# GPU lo hace en ~0,15 s. Es el mayor ahorro fijo del camino de voz, así que "auto"
# intenta la GPU primero y cae a CPU sin drama si falta algo (ver voz._get_whisper).
STT_DEVICE = os.getenv("CRISTOPHER_STT_DEVICE", "auto").strip().lower()
VOZ_DEFECTO = "es_ES-davefx-medium"  # nombre de la voz Piper por defecto

# --- Voz ElevenLabs (TTS en la nube, opcional) --------------------------------
# Sin esta key, CRISTOPHER sigue hablando solo con Piper (100% local), igual que
# TAVILY_API_KEY degrada a DuckDuckGo sin key.
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "").strip()
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_flash_v2_5")
ELEVENLABS_CACHE_DIR = VOICE_DIR / "elevenlabs_cache"  # audio ya sintetizado, por hash de texto+voz+modelo

# --- Arranque por 2 palmadas + música ----------------------------------------
# Escucha ambiental ligera (cristopher/escucha.py): 2 palmadas despiertan el HUD y
# suena la canción. Umbrales ajustables por entorno para calibrar según el micro.
PALMADA_FACTOR   = float(os.getenv("CRISTOPHER_PALMADA_FACTOR", "40"))    # pico / suelo de ruido (subido para evitar falsos positivos)
PALMADA_UMBRAL   = float(os.getenv("CRISTOPHER_PALMADA_UMBRAL", "1"))     # pico mínimo absoluto (subido para evitar falsos positivos)
PALMADA_GAP_MIN  = float(os.getenv("CRISTOPHER_PALMADA_GAP_MIN", "0.12")) # s mínimos entre palmadas
PALMADA_GAP_MAX  = float(os.getenv("CRISTOPHER_PALMADA_GAP_MAX", "0.6"))  # s máximos entre palmadas
PALMADA_COOLDOWN = float(os.getenv("CRISTOPHER_PALMADA_COOLDOWN", "5"))   # s de guarda tras disparar
# Modo normal corre sin consola (pythonw vía autostart): nada de print(), todo a este log.
ESCUCHA_LOG = DATA / "escucha.log"
# Si este archivo existe, escucha.py no abre el micro (o corta si ya estaba escuchando).
# Interruptor manual: crear/borrar el archivo activa/desactiva sin tocar el autostart.
ESCUCHA_FLAG_DESACTIVAR = DATA / "escucha.desactivada"
# Canción de arranque: se abre en una pestaña de YouTube (se descartó VLC en local, no
# sonaba en esta máquina). URL exacta si la fijas; si no, se busca por la query.
CANCION_YOUTUBE_URL   = os.getenv("CRISTOPHER_CANCION_YOUTUBE_URL", "").strip()
CANCION_YOUTUBE_QUERY = os.getenv("CRISTOPHER_CANCION_YOUTUBE_QUERY", "AC/DC Back In Black")

# Modelo de embeddings para el recuerdo semántico (free tier, dim 3072).
EMBED_MODEL = os.getenv("CRISTOPHER_EMBED_MODEL", "gemini-embedding-001")

# --- Módulo de música (Tanda A) ----------------------------------------------
# Motor: VLC (python-vlc) + yt-dlp para "cualquier canción" de la web. Requiere VLC
# 64-bit instalado en el sistema (para libvlc). La biblioteca local vive en data/musica
# (gitignored como el resto de data/); el resolver la crea al arrancar.
MUSICA_DIR    = DATA / "musica"                                   # biblioteca local
MUSICA_VOLUMEN = int(os.getenv("CRISTOPHER_MUSICA_VOLUMEN", "70"))  # volumen inicial 0-100
# Formato de audio que yt-dlp entrega a VLC (stream directo, sin descargar).
YTDLP_FORMAT  = os.getenv("CRISTOPHER_YTDLP_FORMAT", "bestaudio/best")
# Carpeta de VLC PORTABLE (fallback si VLC no está instalado en el sistema). El
# reproductor busca libvlc.dll aquí y apunta python-vlc a ella; si el sistema ya tiene
# VLC, esto se ignora. Sobrescribible con CRISTOPHER_VLC_DIR. Por defecto data/vlc.
VLC_DIR       = Path(os.getenv("CRISTOPHER_VLC_DIR", str(DATA / "vlc")))

# --- Motor de huella digital por pivotes (huella.py, Tanda A) ----------------
# Dossiers de OSINT sobre terceros: base propia y aislada (no data/memory.db, que
# guarda hechos/notas/tareas del propio usuario), ciclo de vida y borrado distintos.
HUELLA_DIR = DATA / "huella"
# Maigret puede tardar varios minutos si escanea sus 3000+ sitios; se acota con
# --top-sites y se da un timeout generoso de subproceso por herramienta.
HUELLA_TIMEOUT = 180
HUELLA_MAIGRET_TOP_SITES = int(os.getenv("CRISTOPHER_HUELLA_TOP_SITES", "500"))

# --- Motor de huella digital: bucle de pivote (huella.py, Tanda C) -----------
# Profundidad y topes del BFS que encadena buscar_username/buscar_email/buscar_telefono
# automáticamente — cinturón y tirantes contra bucles infinitos/explosión de nodos.
HUELLA_PROFUNDIDAD_MAX = int(os.getenv("CRISTOPHER_HUELLA_PROFUNDIDAD", "2"))
# Cuántos url_perfil se exploran por cada pivote resuelto. Verificado con datos reales
# (alias con 30+ perfiles hallados): un tope de 5 dejaba fuera sitios con extracción
# real conocida (GitHub) por un solo puesto de diferencia frente a sitios sin scheme.
HUELLA_MAX_PIVOTES_POR_NIVEL = 10
HUELLA_MAX_NODOS_TOTAL = 40        # tope duro de pivotes visitados en toda la investigación
HUELLA_EXTRACCION_TIMEOUT = 8      # s por fetch de socid_extractor.parse (una URL de perfil)

# --- Motor de huella digital: disyuntor + parada temprana (huella.py, Tanda F) --
# Presupuesto de tiempo TOTAL de una `investigar()` — cinturón adicional al tope de
# nodos: con Maigret pudiendo tardar hasta HUELLA_TIMEOUT por pivote, 40 nodos
# secuenciales podrían tardar horas en el peor caso. 20 min por defecto.
HUELLA_TIEMPO_MAX_SEGUNDOS = int(os.getenv("CRISTOPHER_HUELLA_TIEMPO_MAX", "1200"))
# Pivotes seguidos sin aportar NINGÚN identificador nuevo antes de cortar el BFS
# por rendimientos decrecientes (aunque queden nodos en cola y tope sin agotar).
HUELLA_VENTANA_SIN_NOVEDAD = 5

# --- Motor de huella digital: correlación avanzada (huella.py, Tanda D) ------
# Distancia de Hamming (hash de 64 bits) para enlazar dos avatares como "el mismo".
# Conservador a propósito: el propio documento avisa de falsos positivos con avatares
# genéricos/por defecto — verificado con avatares reales distintos (distancia 24).
HUELLA_PHASH_UMBRAL = 6
HUELLA_AVATAR_TIMEOUT = 8          # s por descarga de avatar para pHash
# Dorking del pivote nombre: vía `ddgs` (DuckDuckGo), no navegador — Google bloquea el
# Chromium headless sin perfil persistente con un muro anti-bot ("unusual traffic"),
# verificado real (no hipotético) al probar el dorking por Playwright headless.
HUELLA_DORK_RESULTADOS_MAX = 5

# --- Motor de huella digital: disyuntor persistente (huella.py, Tanda G) -----
# Cuánto dura el enfriamiento de una fuente bloqueada/con fallos repetidos MÁS ALLÁ
# de la investigación en curso (persistido en huella.db) — evita que la siguiente
# `investigar()` reintente de inmediato una fuente que ya se sabe bloqueada.
HUELLA_DISYUNTOR_COOLDOWN_SEGUNDOS = int(os.getenv("CRISTOPHER_HUELLA_COOLDOWN", "600"))

# --- Motor de huella digital: paralelización del BFS por nivel (huella.py, Tanda N) --
# Pivotes de tipos DISTINTOS (alias/email/teléfono/nombre) del MISMO nivel del BFS
# golpean conjuntos casi disjuntos de sitios externos -- procesarlos en paralelo no
# aumenta el riesgo de bloqueo por sitio, solo corta el tiempo de reloj. Tope
# prudente (no "cuantos más mejor"): cada pivote YA lanza sus propias fuentes en
# paralelo por dentro (hasta 3 workers en buscar_username), así que un tope bajo
# aquí evita multiplicar la concurrencia total sin necesidad.
HUELLA_BFS_WORKERS_POR_NIVEL = int(os.getenv("CRISTOPHER_HUELLA_BFS_WORKERS", "3"))

# --- Motor de huella digital: correlación por texto/bio (huella.py, Tanda K) --
# Umbral de similitud (SequenceMatcher.ratio(), 0-1) para dar por buena una bio
# casi idéntica entre cuentas de dossiers distintos. Alto a propósito: bios
# genéricas ("amante de la música, viajera") no deben correlacionar por azar —
# solo texto CASI literal cuenta como señal (más débil que un enlace exacto,
# que no depende de este umbral).
HUELLA_BIO_SIMILITUD_UMBRAL = float(os.getenv("CRISTOPHER_HUELLA_BIO_UMBRAL", "0.85"))

# --- Motor de huella digital: pivote dominio (huella.py, Tanda O) ------------
# crt.sh (certificate transparency) es lento/intermitente sin SLA propio --
# verificado real (timeout de 15s agotado contra un dominio grande). 20s de
# margen antes de darlo por caído para esa investigación (cubierto por el
# disyuntor de fuente, igual que Maigret).
HUELLA_CRTSH_TIMEOUT = int(os.getenv("CRISTOPHER_HUELLA_CRTSH_TIMEOUT", "20"))
HUELLA_WAYBACK_TIMEOUT = int(os.getenv("CRISTOPHER_HUELLA_WAYBACK_TIMEOUT", "15"))
# Tope de snapshots históricos a traer por dominio -- un dominio con mucho
# historial puede tener miles, y aquí solo interesa una muestra reciente, no
# el CDX completo.
HUELLA_WAYBACK_LIMITE = int(os.getenv("CRISTOPHER_HUELLA_WAYBACK_LIMITE", "20"))

# --- Motor de huella digital: síntesis narrativa (huella.py, Tanda P) --------
# Resumen narrativo corto (3-4 frases) antepuesto al detalle estructurado de un
# dossier/investigación, vía una llamada suelta a Gemini (mismo patrón que
# proactivo.py::_resumir_sesion_terminada). Activable/desactivable: cada
# búsqueda pasaría a hacer una llamada extra a Gemini, y el usuario puede
# preferir desactivarlo si le preocupa la cuota gratuita.
HUELLA_NARRATIVA_ACTIVA = os.getenv("CRISTOPHER_HUELLA_NARRATIVA", "1") == "1"
HUELLA_NARRATIVA_TIMEOUT = int(os.getenv("CRISTOPHER_HUELLA_NARRATIVA_TIMEOUT", "15"))

# --- Motor de huella digital: búsqueda por cara, 2º motor (huella.py, Tanda S) --
# Baidu Images además de Yandex — "cuantas más fuentes mejor" (decisión explícita
# del usuario), aunque la mitad no encuentren nada. Desactivable sin tocar código
# si algún día empieza a bloquear (mismo espíritu que HUELLA_NARRATIVA_ACTIVA).
HUELLA_CARA_BAIDU_ACTIVO = os.getenv("CRISTOPHER_HUELLA_CARA_BAIDU", "1") == "1"

# --- Búsqueda por cara, 3er motor: FaceCheck.ID (API REST, de pago) ------------
# Sin token el motor se omite (y se dice en el dossier). Cada búsqueda real cuesta
# 3 créditos (~0,30 USD); en modo demo no gasta nada pero los resultados no valen
# (solo escanea 100k caras) — por eso demo viene ENCENDIDO hasta que se ponga a 0.
FACECHECK_API_TOKEN = os.getenv("FACECHECK_API_TOKEN", "")
HUELLA_FACECHECK_DEMO = os.getenv("CRISTOPHER_FACECHECK_DEMO", "1") == "1"
HUELLA_FACECHECK_SCORE_MIN = int(os.getenv("CRISTOPHER_FACECHECK_SCORE_MIN", "80"))
HUELLA_FACECHECK_TIMEOUT = int(os.getenv("CRISTOPHER_FACECHECK_TIMEOUT", "180"))

# --- Integración de WhatsApp (Baileys, Node.js) -------------------------------
# Baileys es una librería NO OFICIAL que reimplementa el protocolo de WhatsApp Web;
# usarla conlleva riesgo de que Meta limite o banee el número. Decisión ya tomada por
# el usuario, solo se anota. Requiere Node.js instalado (segundo runtime del proyecto,
# fuera del venv de Python) y `npm install` dentro de whatsapp/.
WHATSAPP_DIR = ROOT / "whatsapp"                  # servicio Node, hermano de cristopher/
WHATSAPP_DATA = DATA / "whatsapp"                 # sesión + histórico local (gitignored)
WHATSAPP_SESSION_DIR = WHATSAPP_DATA / "session"  # credenciales Baileys (useMultiFileAuthState)
WHATSAPP_STORE_DIR = WHATSAPP_DATA / "store"      # histórico de mensajes en JSON por chat
WHATSAPP_LOG = WHATSAPP_DATA / "server.log"       # stdout/stderr del proceso Node
WHATSAPP_PORT = int(os.getenv("CRISTOPHER_WHATSAPP_PORT", "8766"))
# Interruptor por máquina (plan "Cristopher en la nube", fase B): WhatsApp vive SOLO en el servidor. En el
# PC se pone CRISTOPHER_WHATSAPP=off para que nunca lance Node ni vigile el chat — con
# dos sesiones vinculadas, cada /Cristopher se ejecutaría dos veces.
WHATSAPP_ACTIVO = os.getenv("CRISTOPHER_WHATSAPP", "on").strip().lower() != "off"
WHATSAPP_START_TIMEOUT = 20   # s: esperando a que /health responda tras lanzar el proceso Node
WHATSAPP_HTTP_TIMEOUT = 15    # s: timeout por request a la API del servicio Node

# Control remoto por WhatsApp (chat "Note to self"): un mensaje con este prefijo en
# el chat contigo mismo se ejecuta como una orden normal al agente (ver
# whatsapp_comandos.py); el resto del chat sigue siendo notas sueltas, se ignora.
# Poll dedicado y más rápido que POLL_SEGUNDOS porque aquí sí importa la sensación
# de estar "chateando en vivo" desde el móvil.
WHATSAPP_COMANDO_PREFIJO = "/cristopher"
POLL_WHATSAPP_COMANDOS = int(os.getenv("CRISTOPHER_POLL_WHATSAPP", "7"))

# Si un turno disparado por WhatsApp (comando o nota de voz) tarda más de esto en
# responder, se manda UN aviso de "sigo en ello" por el mismo chat — desde el móvil
# no se ve el HUD, así que el silencio de una tool lenta (huella_investigar, p. ej.)
# se siente como que se colgó. Un solo aviso (no repetido) es suficiente (ver
# hud/__main__.py::_procesar).
WHATSAPP_HEARTBEAT_SEGUNDOS = int(os.getenv("CRISTOPHER_WHATSAPP_HEARTBEAT", "25"))


# --- Fase 1: Modo Control Total (control_total/) ------------------------------
# Atajo global de emergencia (hombre muerto): pynput.keyboard.GlobalHotKeys, mismo
# formato de combo que CANCION_ATAJO_CORTAR (escucha.py). Elegido por el usuario pese
# al aviso de que Ctrl+F3 tiene significado propio en algunas apps (p. ej. "Nuevo
# nombre" en Excel) — pynput no suprime la tecla, así que la app en foco también la
# recibe. Sin colisión con Ctrl+Shift+Esc (Task Manager) ni Ctrl+M (escucha.py).
CONTROL_TOTAL_HOTKEY = os.getenv("CRISTOPHER_CONTROL_TOTAL_HOTKEY", "<ctrl>+<f3>")
CONTROL_TOTAL_LOG = DATA / "control_total.log"
CONTROL_TOTAL_LOG_MAXLEN = 500   # tope de entradas de auditoría en memoria (deque)
# Límite por defecto de una sesión de control (lo consumirá el bucle de Fase 2; se fija
# ya porque condiciona cómo se escribe todo lo demás). Mismo orden de magnitud que
# SUBAGENT_TIMEOUT (600s) y MAX_STEPS (40, bucle ReAct principal en agent.py), escalado
# porque una sesión de control visual (percepción->decisión->acción) es más lenta por paso.
CONTROL_TOTAL_SESION_TIMEOUT = 600      # s
CONTROL_TOTAL_SESION_MAX_PASOS = 300

# --- Fase 2: bucle percepción->decisión->acción + guardarraíles ---------------
# Atajo de autocompletado del gestor de contraseñas (Bitwarden/1Password/...),
# disparado por guardarrailes.py en vez de escribir la contraseña. Vacío por
# defecto (sin gestor configurado): el guardarraíl pausa y pide rellenarla a
# mano en su lugar.
CONTROL_TOTAL_GESTOR_CONTRASENAS_HOTKEY = os.getenv("CRISTOPHER_GESTOR_CONTRASENAS_HOTKEY", "")

# --- Fase 3: widget flotante + borde de pantalla -------------------------------
CONTROL_TOTAL_WIDGET_POS = DATA / "control_total_widget.json"  # posición recordada
CONTROL_TOTAL_OVERLAY_COLOR = "#2f8fff"   # azul del borde (mismo tono que el HUD)

# --- Fase 4: PID-guard (no abrir un segundo widget/borde si ya hay uno vivo) ----
CONTROL_TOTAL_WIDGET_PID = DATA / "control_total_widget.pid"
CONTROL_TOTAL_OVERLAY_PID = DATA / "control_total_overlay.pid"

# --- Fase 1: Modo Seguro (seguro.py) -------------------------------------------
SEGURO_OVERLAY_PID = DATA / "seguro_overlay.pid"   # PID-guard del overlay de bloqueo
SEGURO_OVERLAY_LOG = DATA / "seguro_overlay.log"   # crashes del overlay: corre bajo
                                                    # pythonw, sin stdout/stderr (bpo-13120)
SEGURO_WEBVIEW_CACHE = DATA / "seguro_webview_cache"  # ver seguro_overlay.py::lanzar


class ConfigError(RuntimeError):
    """Fallo de configuración que impide arrancar (p. ej. falta la API key)."""


def get_api_key() -> str:
    """Devuelve la GEMINI_API_KEY o lanza ConfigError con instrucciones claras."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise ConfigError(
            "Falta GEMINI_API_KEY.\n"
            "  1) Consíguela gratis en https://aistudio.google.com/apikey\n"
            "  2) Copia .env.example a .env y pega la clave ahí, o exporta\n"
            "     la variable de entorno GEMINI_API_KEY antes de arrancar."
        )
    return key
