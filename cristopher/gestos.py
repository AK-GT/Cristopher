"""Reconocimiento de gestos de la mano (MediaPipe Hand Landmarker, reglas geométricas).

Núcleo SIN cámara y SIN hilos: `ReconocedorGestos.procesar(frame_bgr, ts_ms) -> list[Evento]`.
Lo usan el hilo de gestos del HUD (cristopher/gestos_hilo.py) y el banco de pruebas
`prototipo_gestos.py` (raíz). El frame debe llegar YA en espejo: "derecha" es la derecha de
quien se mira.

Gestos (todos estáticos salvo la palma, que cuenta el tiempo quieta): palma abierta quieta ~1 s
(ACTIVAR/DESACTIVAR), índice solo apuntando de lado (APUNTAR_IZQ/DER), pulgar arriba/abajo,
puño y pinza. Solo la palma funciona en INACTIVO; el resto exige ACTIVO: es la defensa contra
los falsos positivos al hablar con las manos. Se descartó el deslizamiento: dependía de la
velocidad y del desenfoque de la cámara y fallaba en la práctica.
"""

from __future__ import annotations

import shutil
import urllib.request
from collections import Counter, deque
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

_BASE_URL = "https://storage.googleapis.com/mediapipe-models/"
MANO_URL = _BASE_URL + "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
GR_URL = _BASE_URL + "gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task"

# Umbrales ajustables en vivo (teclas 1-8) y persistibles (tecla 's'). Todas las
# distancias van en "tamaños de mano" (muñeca -> base del corazón), no en px: así
# valen igual cerca y lejos de la cámara.
CFG = {
    "quietud": 0.30,         # la muñeca no se mueve más de esto durante la palma quieta
    "direccion": 1.5,        # apuntar/pulgar: el eje dominante debe ser ≥ esto × el otro
    "pinza": 0.25,           # distancia pulgar-índice máxima para la pinza
    "sostenido_ms": 200,     # puño, apuntar y pulgar arriba: tiempo que hay que mantenerlos (300 / 1.5)
}
LIMITES = {  # (mínimo, máximo, paso)
    "quietud": (0.05, 1.0, 0.05),
    "direccion": (1.0, 4.0, 0.25),
    "pinza": (0.05, 0.6, 0.02),
    "sostenido_ms": (150, 800, 50),
}

# Constantes de diseño (fijas: lo que se calibra a ojo está arriba, en CFG).
RATIO_DEDO = 1.2          # dedo extendido: |punta-muñeca| > RATIO * |PIP-muñeca|
RATIO_PULGAR = 1.1        # pulgar extendido: |punta-meñique_base| > RATIO * |MCP-meñique_base|
VOTOS = 5                 # ventana de mayoría de votos para suavizar la postura
T_PALMA_MS = 1000         # palma quieta
SOSTENIDAS = ("PUNO", "PINZA", "APUNTAR_IZQ", "APUNTAR_DER", "PULGAR_ARRIBA", "PULGAR_ABAJO")
PINZA_MS = 150            # la pinza es corta a propósito; el resto usa CFG["sostenido_ms"]
COOLDOWN_MS = 600         # tras cada evento
LARGO_MIN_APUNTAR = 0.5   # |base->punta del índice| mínimo, en tamaños de mano (descarta apuntar a cámara)
LARGO_MIN_PULGAR = 0.5    # |MCP->punta del pulgar| mínimo, en tamaños de mano
HIST_MS = 500             # historial de la muñeca (solo para mostrar la velocidad)
HUECO_MAX_MS = 250        # un hueco mayor sin mano rompe el historial de movimiento
DESCARTE_VISIBLE_MS = 1500

EVENTOS = ("ACTIVAR", "DESACTIVAR", "APUNTAR_IZQ", "APUNTAR_DER", "PULGAR_ARRIBA", "PULGAR_ABAJO", "PUNO", "PINZA")


# --------------------------------------------------------------------------------
# Descarga de modelos
# --------------------------------------------------------------------------------
def descargar(url: str, destino: Path, etiqueta: str) -> bool:
    """Descarga con barra de progreso. Devuelve False y explica el fallo, sin lanzar."""
    if destino.exists() and destino.stat().st_size > 0:
        return True
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(destino.suffix + ".parcial")
    print(f"[modelos] Descargando {etiqueta}...")
    try:
        def progreso(bloques, tam_bloque, total):
            if total <= 0:
                return
            pct = min(100, bloques * tam_bloque * 100 // total)
            print(f"\r[modelos] {etiqueta}: {pct}%", end="", flush=True)

        urllib.request.urlretrieve(url, tmp, reporthook=progreso)
        print()
        shutil.move(str(tmp), str(destino))
        return True
    except Exception as exc:
        print(f"\n[modelos] FALLÓ la descarga de {etiqueta}: {exc}")
        print(f"[modelos] Descárgalo a mano desde:\n    {url}")
        print(f"[modelos] y guárdalo en:\n    {destino}")
        tmp.unlink(missing_ok=True)
        return False


# --------------------------------------------------------------------------------
# Tipos
# --------------------------------------------------------------------------------
@dataclass(frozen=True)
class Evento:
    tipo: str            # uno de EVENTOS
    timestamp: int       # ts_ms del frame que lo disparó (el reloj que pasa el llamante)
    confianza: float     # 0..1, heurística (ver cada gesto)
    detalle: str = ""


@dataclass
class Rasgos:
    """Lo que se mide en UN frame, sin memoria."""
    tam: float                       # muñeca(0) -> base del corazón(9), en px
    muneca: tuple[float, float]
    extendidos: tuple[bool, ...]     # pulgar, índice, corazón, anular, meñique
    dist_pinza: float                # |4-8| / tam
    postura: str                     # ABIERTA | PUNO | PINZA | APUNTAR_* | PULGAR_ARRIBA | PULGAR_ABAJO | VICTORIA | TRES_DEDOS | OTRA
    nota: str = ""                   # por qué una postura casi-gesto no lo es (para calibrar)
    indice: tuple[float, float] = (0.0, 0.0)   # punta del índice (landmark 8) en px: lo usa el cursor


@dataclass
class Diagnostico:
    """Todo lo que la ventana de depuración necesita pintar; solo lectura."""
    mano: bool = False
    puntos: np.ndarray | None = None
    rasgos: Rasgos | None = None
    postura: str = "NINGUNA"         # suavizada por mayoría de votos
    velocidad: float = 0.0           # tamaños de mano por segundo
    estado: str = "INACTIVO"
    candidato: str = ""
    progreso: float = 0.0            # 0..1 del candidato
    descarte: str = ""
    modo: str = "reglas"
    umbrales: dict = field(default_factory=dict)


# --------------------------------------------------------------------------------
# Geometría pura (sin estado: se puede probar con puntos sintéticos)
# --------------------------------------------------------------------------------
def _d(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(a - b))


def dedos_extendidos(pts: np.ndarray) -> tuple[bool, ...]:
    """(pulgar, índice, corazón, anular, meñique). Por distancias a la muñeca, nunca por
    la coordenada y absoluta: así vale con la mano girada. El pulgar va aparte porque
    se pliega lateralmente: se compara contra la base del meñique."""
    pulgar = _d(pts[4], pts[17]) > RATIO_PULGAR * _d(pts[2], pts[17])
    resto = tuple(
        _d(pts[punta], pts[0]) > RATIO_DEDO * _d(pts[pip], pts[0])
        for punta, pip in ((8, 6), (12, 10), (16, 14), (20, 18))
    )
    return (pulgar, *resto)


def analizar_mano(pts: np.ndarray, cfg: dict, etiqueta_gr: str | None = None) -> Rasgos:
    """Postura de un frame. `etiqueta_gr` (None = reglas propias) es la categoría del
    Gesture Recognizer; en ese modo sustituye a ABIERTA/PUNO/PULGAR_ARRIBA. Pinza y
    apuntar son siempre geométricos (el Recognizer no los tiene).

    APUNTAR y PULGAR_ARRIBA usan la dirección ABSOLUTA en la imagen (derecha/izquierda/
    arriba de verdad), a diferencia de los dedos extendidos, que son rotacionalmente
    invariantes: aquí el sentido ES el significado del gesto."""
    tam = max(_d(pts[0], pts[9]), 1e-6)
    ext = dedos_extendidos(pts)
    dist_pinza = _d(pts[4], pts[8]) / tam
    k = cfg["direccion"]
    postura, nota = "OTRA", ""

    if dist_pinza < cfg["pinza"] and sum(ext[2:]) >= 2:
        # Yema con yema y el resto relajado-abierto (≥2 de 3): lo que la separa de un
        # puño, donde el pulgar también roza el índice.
        postura = "PINZA"
    elif ext[1] and ext[2] and ext[3] and not ext[4]:      # tres dedos (cambiar de pestaña en el PC)
        postura = "TRES_DEDOS"
    elif ext[1] and ext[2] and not ext[3] and not ext[4]:  # índice y corazón: "victoria" (scroll del PC)
        postura = "VICTORIA"
    elif ext[1] and not any(ext[2:]):                      # índice solo (el pulgar da igual)
        vx, vy = pts[8] - pts[5]
        if abs(vx) >= k * abs(vy) and np.hypot(vx, vy) / tam >= LARGO_MIN_APUNTAR:
            postura = "APUNTAR_DER" if vx > 0 else "APUNTAR_IZQ"
        else:
            nota = f"indice solo, pero no apunta de lado ({abs(vx) / max(abs(vy), 1e-6):.1f} < {k:g})"
    elif not any(ext[1:]):                                 # cuatro dedos plegados: ¿pulgar arriba?
        # No se usa ext[0]: con el pulgar vertical la punta apenas se aleja del meñique y
        # esa regla lo daría por plegado. Basta con que apunte hacia arriba y sea largo
        # (un pulgar apoyado sobre el puño es corto y horizontal).
        vx, vy = pts[4] - pts[2]
        if -vy >= k * abs(vx) and -vy / tam >= LARGO_MIN_PULGAR:
            postura = "PULGAR_ARRIBA"
        elif vy >= k * abs(vx) and vy / tam >= LARGO_MIN_PULGAR:
            postura = "PULGAR_ABAJO"
        elif ext[0]:
            nota = "pulgar solo, pero no apunta hacia arriba ni abajo"
    if postura == "OTRA" and not nota:
        if etiqueta_gr is not None:
            postura = {"Open_Palm": "ABIERTA", "Closed_Fist": "PUNO",
                       "Thumb_Up": "PULGAR_ARRIBA"}.get(etiqueta_gr, "OTRA")
        else:
            n = sum(ext)
            postura = "ABIERTA" if n == 5 else "PUNO" if n == 0 else "OTRA"
    return Rasgos(tam, (float(pts[0][0]), float(pts[0][1])), ext, dist_pinza, postura, nota,
                  (float(pts[8][0]), float(pts[8][1])))


# --------------------------------------------------------------------------------
# Reconocedor
# --------------------------------------------------------------------------------
class ReconocedorGestos:
    def __init__(self, cfg: dict, modelo_mano: Path, modelo_gr: Path | None = None):
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        self._mp = mp
        self._mp_python = mp_python
        self._vision = vision
        self.cfg = cfg
        self._modelo_gr = modelo_gr
        self._gr = None
        self.usa_gr = False

        self._mano = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(modelo_mano)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
        ))

        self.estado = "INACTIVO"
        # Con False, la palma quieta solo ACTIVA: en ACTIVO se ignora. El control del PC lo pone así
        # porque la mano abierta es con la que se mueve el ratón y, al pararse, desactivaría el modo.
        self.palma_desactiva = True
        self.diag = Diagnostico()
        self._ultimo_ts = -1
        self._votos: deque[str] = deque(maxlen=VOTOS)
        self._hist: deque[tuple[int, float, float, str]] = deque()   # ts, x, y, postura cruda
        self._palma: list[tuple[int, float, float]] = []
        self._palma_bloq = False
        self._sost_postura: str | None = None
        self._sost_desde = 0
        self._sost_consumido = False
        self._cooldown_hasta = 0
        self._descarte = ("", 0)

    # -- API pública ---------------------------------------------------------------
    def activar_gesture_recognizer(self, on: bool) -> bool:
        """Cambia entre reglas propias y Gesture Recognizer. False (y se queda en reglas)
        si no se pudo cargar el modelo."""
        if not on:
            self.usa_gr = False
            return True
        if self._gr is None:
            if self._modelo_gr is None or not self._modelo_gr.exists():
                return False
            try:
                v, bp = self._vision, self._mp_python
                self._gr = v.GestureRecognizer.create_from_options(v.GestureRecognizerOptions(
                    base_options=bp.BaseOptions(model_asset_path=str(self._modelo_gr)),
                    running_mode=v.RunningMode.VIDEO,
                    num_hands=1,
                ))
            except Exception as exc:
                print(f"[gr] No se pudo cargar el Gesture Recognizer: {exc}")
                return False
        self.usa_gr = True
        return True

    def procesar(self, frame_bgr: np.ndarray, ts_ms: int) -> list[Evento]:
        # MediaPipe exige timestamps estrictamente crecientes en modo VIDEO.
        ts = max(int(ts_ms), self._ultimo_ts + 1)
        self._ultimo_ts = ts
        pts, etiqueta = self._detectar(frame_bgr, ts)
        return self._actualizar(pts, etiqueta, ts)

    def cerrar(self) -> None:
        self._mano.close()
        if self._gr is not None:
            self._gr.close()

    # -- Detección -----------------------------------------------------------------
    def _detectar(self, frame_bgr: np.ndarray, ts: int) -> tuple[np.ndarray | None, str | None]:
        """(puntos en px (21,2) | None, etiqueta del Recognizer | None si va por reglas)."""
        h, w = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        if self.usa_gr:
            res = self._gr.recognize_for_video(img, ts)
            etiqueta = ""
            if res.gestures and res.gestures[0] and res.gestures[0][0].score >= 0.5:
                etiqueta = res.gestures[0][0].category_name
        else:
            res = self._mano.detect_for_video(img, ts)
            etiqueta = None
        if not res.hand_landmarks:
            return None, etiqueta
        pts = np.array([[lm.x * w, lm.y * h] for lm in res.hand_landmarks[0]], dtype=np.float32)
        return pts, etiqueta

    # -- Lógica (separada de la detección para poder probarla con puntos sintéticos) --
    def _actualizar(self, pts: np.ndarray | None, etiqueta: str | None, ts: int) -> list[Evento]:
        eventos: list[Evento] = []
        cfg = self.cfg

        rasgos = analizar_mano(pts, cfg, etiqueta) if pts is not None else None
        self._votos.append(rasgos.postura if rasgos else "NINGUNA")
        postura, n = Counter(self._votos).most_common(1)[0]
        if n < 3:
            postura = "OTRA"
        confianza = n / len(self._votos)

        candidato, progreso, velocidad = "", 0.0, 0.0
        if rasgos is None:
            self._reiniciar_seguimiento()
        else:
            self._registrar(ts, rasgos)
            velocidad = self._velocidad(rasgos.tam)
            if postura == "ABIERTA":
                candidato, progreso = self._palma_quieta(ts, rasgos, confianza, eventos)
            else:
                self._palma.clear()
                self._palma_bloq = False
                if postura in SOSTENIDAS:
                    candidato, progreso = postura, self._sostenido(ts, postura, confianza, eventos)
                else:
                    self._sost_postura = None

        d = self.diag
        d.mano, d.puntos, d.rasgos = rasgos is not None, pts, rasgos
        d.postura, d.velocidad, d.estado = postura if rasgos else "NINGUNA", velocidad, self.estado
        d.candidato, d.progreso = candidato, progreso
        texto, t_desc = self._descarte
        d.descarte = texto if ts - t_desc <= DESCARTE_VISIBLE_MS else ""
        d.modo = "gesture recognizer" if self.usa_gr else "reglas"
        d.umbrales = dict(cfg)
        return eventos

    # -- Gestos --------------------------------------------------------------------
    def _palma_quieta(self, ts: int, r: Rasgos, conf: float, eventos: list[Evento]) -> tuple[str, float]:
        self._sost_postura = None
        if self.estado == "ACTIVO" and not self.palma_desactiva:
            self._palma.clear()
            return "", 0.0
        if self._palma_bloq:               # ya disparó: hay que soltar la palma
            return "", 0.0
        x, y = r.muneca
        self._palma.append((ts, x, y))
        xs = [p[1] for p in self._palma]
        ys = [p[2] for p in self._palma]
        movimiento = float(np.hypot(max(xs) - min(xs), max(ys) - min(ys))) / r.tam
        if movimiento > self.cfg["quietud"]:
            # Solo se explica si la palma llevaba un rato quieta (intento real).
            if ts - self._palma[0][0] >= T_PALMA_MS / 3:
                self._marcar_descarte(ts, f"palma en movimiento ({movimiento:.2f} > {self.cfg['quietud']:.2f})")
            self._palma = [(ts, x, y)]
            return "PALMA", 0.0
        prog = (ts - self._palma[0][0]) / T_PALMA_MS
        if prog >= 1.0:
            self._palma_bloq = True
            self._palma.clear()
            if self.estado == "INACTIVO":
                self.estado = "ACTIVO"
                tipo = "ACTIVAR"
            else:
                self.estado = "INACTIVO"
                tipo = "DESACTIVAR"
            self._cooldown_hasta = ts + COOLDOWN_MS
            eventos.append(Evento(tipo, ts, conf, f"palma quieta {movimiento:.2f} tam"))
            return "", 0.0
        return "PALMA", prog

    def _sostenido(self, ts: int, postura: str, conf: float, eventos: list[Evento]) -> float:
        """Gestos estáticos: hay que mantenerlos T ms y se disparan una sola vez por gesto."""
        if self._sost_postura != postura:
            self._sost_postura, self._sost_desde, self._sost_consumido = postura, ts, False
        necesario = PINZA_MS if postura == "PINZA" else self.cfg["sostenido_ms"]
        transcurrido = ts - self._sost_desde
        if self._sost_consumido:
            return 1.0
        if transcurrido < necesario:
            return transcurrido / necesario
        self._sost_consumido = True
        motivo = self._motivo_bloqueo(ts)
        if motivo:
            self._marcar_descarte(ts, f"{postura}: {motivo}")
        else:
            self._emitir(eventos, ts, postura, conf, f"sostenido {transcurrido} ms")
        return 1.0

    # -- Auxiliares ----------------------------------------------------------------
    def _motivo_bloqueo(self, ts: int) -> str | None:
        if self.estado != "ACTIVO":
            return "visto, ignorado: inactivo"
        if ts < self._cooldown_hasta:
            return "cooldown"
        return None

    def _emitir(self, eventos: list[Evento], ts: int, tipo: str, conf: float, detalle: str) -> None:
        eventos.append(Evento(tipo, ts, round(float(conf), 2), detalle))
        self._cooldown_hasta = ts + COOLDOWN_MS

    def _marcar_descarte(self, ts: int, texto: str) -> None:
        self._descarte = (texto, ts)

    def _registrar(self, ts: int, r: Rasgos) -> None:
        if self._hist and ts - self._hist[-1][0] > HUECO_MAX_MS:   # la mano desapareció un rato
            self._hist.clear()
            self._palma.clear()
        self._hist.append((ts, r.muneca[0], r.muneca[1], r.postura))
        while self._hist and ts - self._hist[0][0] > HIST_MS:
            self._hist.popleft()

    def _velocidad(self, tam: float) -> float:
        recientes = [h for h in self._hist if self._hist[-1][0] - h[0] <= 150]
        if len(recientes) < 2 or recientes[-1][0] == recientes[0][0]:
            return 0.0
        dx = recientes[-1][1] - recientes[0][1]
        dy = recientes[-1][2] - recientes[0][2]
        return float(np.hypot(dx, dy)) / tam / ((recientes[-1][0] - recientes[0][0]) / 1000)

    def _reiniciar_seguimiento(self) -> None:
        self._palma.clear()
        self._palma_bloq = False
        self._sost_postura = None
