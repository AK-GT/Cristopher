#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Prototipo de GESTOS CON LA MANO — banco de pruebas independiente, no producto.

Qué hace:
  - Abre tu webcam y detecta UNA mano (MediaPipe Hand Landmarker, 21 puntos, CPU).
  - Reconoce 5 gestos con reglas geométricas sobre esos puntos (sin entrenar nada). Todos
    menos la palma son ESTÁTICOS (se mantienen una fracción de segundo): un gesto en
    movimiento depende de la velocidad y del desenfoque de la cámara, y falló en la práctica.
        palma abierta quieta ~1 s  -> ACTIVAR / DESACTIVAR
        índice solo, apuntando de lado -> APUNTAR_IZQ / APUNTAR_DER
        pulgar arriba              -> PULGAR_ARRIBA
        puño sostenido             -> PUNO
        pinza pulgar-índice        -> PINZA
  - Una máquina de estados (INACTIVO/ACTIVO) es la defensa contra los falsos positivos al
    hablar moviendo las manos: en INACTIVO solo cuenta la palma quieta.
  - Te ENSEÑA por qué descarta cada gesto ("inactivo", "cooldown", "poco sostenido"...)
    en vez de esconderlo.

Qué NO hace (a propósito):
  - No está conectado a CRISTOPHER ni ejecuta ninguna acción sobre el sistema. Cada
    evento se pinta, se imprime y se añade a ./proto_gestos_data/eventos.log. Nada más.

`ReconocedorGestos.procesar(frame_bgr, ts_ms) -> list[Evento]` no abre cámara, no usa
hilos y no toca estado global: la cámara y la ventana viven en `main()`. El frame debe
llegar YA en espejo (main lo hace): "derecha" es la derecha de quien se mira en pantalla.

Uso:
    pip install -r requirements-gestos.txt
    python prototipo_gestos.py [--camara N]

Teclas (con la ventana de vídeo enfocada):
    q / ESC   salir
    m         mostrar/ocultar los puntos de la mano
    g         alternar reglas propias / Gesture Recognizer de MediaPipe
    1 / 2     umbral de quietud de la palma       - / +
    3 / 4     lo horizontal/vertical que ha de ir el dedo   - / +
    5 / 6     umbral de la pinza                  - / +
    7 / 8     ms que hay que sostener el gesto    - / +
    s         guardar umbrales en proto_gestos_data/config.json
    c         guardar captura del frame actual
    t         grabar/parar traza por frame en proto_gestos_data/traza.csv (para diagnosticar)
"""

from __future__ import annotations

import json
import shutil
import sys
import time
import urllib.request
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

# --------------------------------------------------------------------------------
# Rutas y config
# --------------------------------------------------------------------------------
RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "proto_gestos_data"
MODELOS = DATA / "modelos"
CAPTURAS = DATA / "capturas"
CONFIG_JSON = DATA / "config.json"
EVENTOS_LOG = DATA / "eventos.log"
TRAZA_CSV = DATA / "traza.csv"

_BASE_URL = "https://storage.googleapis.com/mediapipe-models/"
MANO_URL = _BASE_URL + "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
MANO_PATH = MODELOS / "hand_landmarker.task"
GR_URL = _BASE_URL + "gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task"
GR_PATH = MODELOS / "gesture_recognizer.task"

# Umbrales ajustables en vivo (teclas 1-8) y persistibles (tecla 's'). Todas las
# distancias van en "tamaños de mano" (muñeca -> base del corazón), no en px: así
# valen igual cerca y lejos de la cámara.
CFG = {
    "quietud": 0.30,         # la muñeca no se mueve más de esto durante la palma quieta
    "direccion": 1.5,        # apuntar/pulgar: el eje dominante debe ser ≥ esto × el otro
    "pinza": 0.25,           # distancia pulgar-índice máxima para la pinza
    "sostenido_ms": 300,     # puño, apuntar y pulgar arriba: tiempo que hay que mantenerlos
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
SOSTENIDAS = ("PUNO", "PINZA", "APUNTAR_IZQ", "APUNTAR_DER", "PULGAR_ARRIBA")
PINZA_MS = 150            # la pinza es corta a propósito; el resto usa CFG["sostenido_ms"]
COOLDOWN_MS = 600         # tras cada evento
LARGO_MIN_APUNTAR = 0.5   # |base->punta del índice| mínimo, en tamaños de mano (descarta apuntar a cámara)
LARGO_MIN_PULGAR = 0.5    # |MCP->punta del pulgar| mínimo, en tamaños de mano
HIST_MS = 500             # historial de la muñeca (solo para mostrar la velocidad)
HUECO_MAX_MS = 250        # un hueco mayor sin mano rompe el historial de movimiento
DESCARTE_VISIBLE_MS = 1500

EVENTOS = ("ACTIVAR", "DESACTIVAR", "APUNTAR_IZQ", "APUNTAR_DER", "PULGAR_ARRIBA", "PUNO", "PINZA")
NOMBRES_DEDOS = ("P", "I", "C", "A", "M")

# Conexiones del esqueleto de la mano (21 puntos de MediaPipe).
CONEXIONES = (
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
    (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18),
    (18, 19), (19, 20), (0, 17),
)

VERDE = (80, 220, 100)
ROJO = (60, 60, 240)
GRIS = (150, 150, 150)
AMARILLO = (60, 210, 240)
BLANCO = (245, 245, 245)
CIAN = (230, 200, 40)


# --------------------------------------------------------------------------------
# Descarga de modelos (mismo patrón que prototipo_seguro.py)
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
    postura: str                     # ABIERTA | PUNO | PINZA | APUNTAR_* | PULGAR_ARRIBA | OTRA
    nota: str = ""                   # por qué una postura casi-gesto no lo es (para calibrar)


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
        elif ext[0]:
            nota = "pulgar solo, pero no apunta hacia arriba"
    if postura == "OTRA" and not nota:
        if etiqueta_gr is not None:
            postura = {"Open_Palm": "ABIERTA", "Closed_Fist": "PUNO",
                       "Thumb_Up": "PULGAR_ARRIBA"}.get(etiqueta_gr, "OTRA")
        else:
            n = sum(ext)
            postura = "ABIERTA" if n == 5 else "PUNO" if n == 0 else "OTRA"
    return Rasgos(tam, (float(pts[0][0]), float(pts[0][1])), ext, dist_pinza, postura, nota)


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


# --------------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------------
def cargar_config() -> None:
    if not CONFIG_JSON.exists():
        return
    try:
        guardado = json.loads(CONFIG_JSON.read_text(encoding="utf-8"))
        for clave in CFG:
            if clave in guardado:
                CFG[clave] = float(guardado[clave])
        print(f"[config] Umbrales cargados de {CONFIG_JSON.name}: {CFG}")
    except Exception as exc:
        print(f"[config] {CONFIG_JSON.name} ilegible ({exc}); sigo con los de fábrica.")


def guardar_config() -> None:
    CONFIG_JSON.write_text(json.dumps(CFG, indent=2), encoding="utf-8")
    print(f"[config] Umbrales guardados en {CONFIG_JSON}")


def ajustar(clave: str, signo: int) -> None:
    minimo, maximo, paso = LIMITES[clave]
    CFG[clave] = round(min(maximo, max(minimo, CFG[clave] + signo * paso)), 3)
    print(f"[umbral] {clave} = {CFG[clave]:g}")


# --------------------------------------------------------------------------------
# Dibujo
# --------------------------------------------------------------------------------
ANCHO_PANEL = 300


def texto(img, s, org, color=BLANCO, escala=0.45, grosor=1):
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, escala, (0, 0, 0), grosor + 2, cv2.LINE_AA)
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, escala, color, grosor, cv2.LINE_AA)


def dibujar_mano(img, puntos: np.ndarray, color) -> None:
    p = puntos.astype(int)
    for a, b in CONEXIONES:
        cv2.line(img, tuple(p[a]), tuple(p[b]), color, 2, cv2.LINE_AA)
    for i, (x, y) in enumerate(p):
        cv2.circle(img, (int(x), int(y)), 4 if i in (4, 8) else 3, AMARILLO if i in (0, 4, 8) else BLANCO, -1)


def barra(img, x, y, ancho, frac, color) -> None:
    cv2.rectangle(img, (x, y), (x + ancho, y + 10), (60, 60, 60), -1)
    cv2.rectangle(img, (x, y), (x + int(ancho * max(0.0, min(1.0, frac))), y + 10), color, -1)
    cv2.rectangle(img, (x, y), (x + ancho, y + 10), GRIS, 1)


def dibujar_panel(alto: int, d: Diagnostico, fps: float) -> np.ndarray:
    panel = np.full((alto, ANCHO_PANEL, 3), 28, dtype=np.uint8)
    x, y = 12, 24
    texto(panel, "GESTOS (MVP)", (x, y), CIAN, 0.6, 2)
    y += 22
    texto(panel, f"motor: {d.modo}", (x, y), GRIS)
    y += 30

    texto(panel, "Dedos extendidos", (x, y), BLANCO)
    y += 8
    ext = d.rasgos.extendidos if d.rasgos else (False,) * 5
    for i, (nombre, activo) in enumerate(zip(NOMBRES_DEDOS, ext)):
        x0 = x + i * 52
        cv2.rectangle(panel, (x0, y), (x0 + 44, y + 34), VERDE if (activo and d.mano) else (70, 70, 70), -1)
        cv2.rectangle(panel, (x0, y), (x0 + 44, y + 34), GRIS, 1)
        texto(panel, nombre, (x0 + 15, y + 24), (0, 0, 0) if (activo and d.mano) else BLANCO, 0.6, 2)
    y += 58

    if d.rasgos:
        umbral = d.umbrales.get("pinza", 0)
        color = VERDE if d.rasgos.dist_pinza < umbral else BLANCO
        texto(panel, f"Pinza: {d.rasgos.dist_pinza:.2f}  (umbral {umbral:.2f})", (x, y), color)
        y += 20
        texto(panel, f"Velocidad muneca: {d.velocidad:.1f} tam/s", (x, y))
        y += 20
        texto(panel, f"Tamano mano: {d.rasgos.tam:.0f} px", (x, y))
        y += 20
        texto(panel, f"Postura: {d.postura}  (frame: {d.rasgos.postura})", (x, y), AMARILLO)
        if d.rasgos.nota:
            for linea in _partir(d.rasgos.nota, 34):
                y += 18
                texto(panel, linea, (x, y), GRIS)
    else:
        texto(panel, "Sin mano", (x, y), GRIS)
        y += 60
    y += 32

    texto(panel, "Candidato", (x, y), BLANCO)
    y += 8
    barra(panel, x, y, ANCHO_PANEL - 2 * x, d.progreso, VERDE if d.progreso < 1 else AMARILLO)
    texto(panel, d.candidato or "-", (x, y + 28), VERDE if d.candidato else GRIS, 0.55, 1)
    y += 56
    if d.descarte:
        for linea in _partir(d.descarte, 34):
            texto(panel, linea, (x, y), ROJO)
            y += 18
    y = alto - 92
    texto(panel, "Umbrales (teclas)", (x, y), GRIS)
    u = d.umbrales
    if u:
        texto(panel, f"1/2 quietud {u['quietud']:.2f}   3/4 dir {u['direccion']:.2f}", (x, y + 20), GRIS)
        texto(panel, f"5/6 pinza {u['pinza']:.2f}    7/8 sost {u['sostenido_ms']:.0f}ms", (x, y + 40), GRIS)
    texto(panel, f"FPS {fps:.0f}", (x, alto - 12), VERDE if fps >= 20 else ROJO, 0.55, 1)
    return panel


def _partir(s: str, ancho: int) -> list[str]:
    lineas, actual = [], ""
    for palabra in s.split():
        if len(actual) + len(palabra) + 1 > ancho:
            lineas.append(actual)
            actual = palabra
        else:
            actual = f"{actual} {palabra}".strip()
    return lineas + [actual] if actual else lineas


def dibujar_barra_superior(img, d: Diagnostico) -> None:
    activo = d.estado == "ACTIVO"
    cv2.rectangle(img, (0, 0), (img.shape[1], 34), (0, 0, 0), -1)
    etiqueta = "ACTIVO" if activo else "INACTIVO"
    texto(img, etiqueta, (12, 24), VERDE if activo else GRIS, 0.8, 2)


def dibujar_evento(img, tipo: str) -> None:
    h, w = img.shape[:2]
    (tw, th), _ = cv2.getTextSize(tipo, cv2.FONT_HERSHEY_SIMPLEX, 1.6, 4)
    org = ((w - tw) // 2, (h + th) // 2)
    cv2.rectangle(img, (org[0] - 16, org[1] - th - 16), (org[0] + tw + 16, org[1] + 16), (0, 0, 0), -1)
    texto(img, tipo, org, VERDE, 1.6, 4)


# --------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------
def registrar_evento(ev: Evento) -> None:
    linea = f"{datetime.now().isoformat(timespec='milliseconds')}\t{ev.tipo}\t{ev.confianza:.2f}\t{ev.detalle}"
    print(f"[EVENTO] {linea}")
    with EVENTOS_LOG.open("a", encoding="utf-8") as f:
        f.write(linea + "\n")


def indice_camara() -> int:
    if "--camara" in sys.argv:
        try:
            return int(sys.argv[sys.argv.index("--camara") + 1])
        except (IndexError, ValueError):
            print("[fatal] Uso: --camara N (N = índice entero de la cámara).")
            raise SystemExit(1)
    return 0


def main() -> int:
    for d in (DATA, MODELOS, CAPTURAS):
        d.mkdir(parents=True, exist_ok=True)
    cargar_config()

    if not descargar(MANO_URL, MANO_PATH, "hand_landmarker.task (~8 MB)"):
        print("[fatal] Sin el modelo de la mano no hay nada que probar.")
        return 1

    indice = indice_camara()
    # CAP_DSHOW en Windows: el backend MSMF por defecto añade ~2 s al abrir la cámara.
    cap = cv2.VideoCapture(indice, cv2.CAP_DSHOW if sys.platform == "win32" else 0)
    if not cap.isOpened():
        print(f"\n[fatal] No se pudo abrir la cámara {indice}.")
        print("[fatal] En Windows la cámara es de USO EXCLUSIVO: ¿está el Modo Seguro o")
        print("[fatal] CRISTOPHER usándola? Ciérralos (o Zoom/Teams/Meet) y reintenta.")
        return 1
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    reconocedor = ReconocedorGestos(CFG, MANO_PATH, GR_PATH)
    ventana = "Prototipo gestos"
    cv2.namedWindow(ventana, cv2.WINDOW_AUTOSIZE)

    mostrar_puntos = True
    traza = None   # archivo abierto mientras se graba con 't'
    ultimo_evento: tuple[str, float] | None = None
    intervalos: list[float] = []
    t_prev = time.perf_counter()
    fps = 0.0
    t0 = time.perf_counter()

    print("\n=== Prototipo GESTOS en marcha. Ventana enfocada para las teclas. ===")
    print("=== Palma abierta y quieta ~1 s para ACTIVAR; luego apuntar / pulgar / puño / pinza. ===\n")

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("[fatal] La cámara dejó de entregar frames.")
                return 1
            frame = cv2.flip(frame, 1)   # espejo ANTES de reconocer: derecha = tu derecha
            ahora = time.perf_counter()
            ts_ms = int((ahora - t0) * 1000)

            for ev in reconocedor.procesar(frame, ts_ms):
                registrar_evento(ev)
                ultimo_evento = (ev.tipo, ahora)

            dt = ahora - t_prev
            t_prev = ahora
            if dt > 0:
                intervalos.append(dt)
                fps = 1 / dt if fps == 0 else 0.9 * fps + 0.1 / dt

            d = reconocedor.diag
            if traza:
                r = d.rasgos
                traza.write(f"{ts_ms},{int(d.mano)},{d.postura},{r.postura if r else ''},"
                            f"{r.muneca[0] if r else ''},{r.muneca[1] if r else ''},{r.tam if r else ''},"
                            f"{(r.nota if r else '').replace(',', ';')},{d.estado},{d.descarte}\n")
            vista = frame.copy()
            if d.mano and mostrar_puntos and d.puntos is not None:
                dibujar_mano(vista, d.puntos, VERDE if d.estado == "ACTIVO" else GRIS)
            dibujar_barra_superior(vista, d)
            if ultimo_evento and ahora - ultimo_evento[1] <= 1.0:
                dibujar_evento(vista, ultimo_evento[0])
            cv2.imshow(ventana, np.hstack([vista, dibujar_panel(vista.shape[0], d, fps)]))

            k = cv2.waitKey(1) & 0xFF
            if k in (ord("q"), 27) or cv2.getWindowProperty(ventana, cv2.WND_PROP_VISIBLE) < 1:
                break
            elif k == ord("m"):
                mostrar_puntos = not mostrar_puntos
            elif k == ord("g"):
                if reconocedor.usa_gr:
                    reconocedor.activar_gesture_recognizer(False)
                elif descargar(GR_URL, GR_PATH, "gesture_recognizer.task (~8 MB)") \
                        and reconocedor.activar_gesture_recognizer(True):
                    pass
                else:
                    print("[gr] No disponible: sigo con las reglas propias.")
                print(f"[modo] {'gesture recognizer' if reconocedor.usa_gr else 'reglas propias'}")
            elif k in (ord("1"), ord("2")):
                ajustar("quietud", -1 if k == ord("1") else 1)
            elif k in (ord("3"), ord("4")):
                ajustar("direccion", -1 if k == ord("3") else 1)
            elif k in (ord("5"), ord("6")):
                ajustar("pinza", -1 if k == ord("5") else 1)
            elif k in (ord("7"), ord("8")):
                ajustar("sostenido_ms", -1 if k == ord("7") else 1)
            elif k == ord("s"):
                guardar_config()
            elif k == ord("t"):
                if traza:
                    traza.close()
                    traza = None
                    print(f"[traza] Parada: {TRAZA_CSV}")
                else:
                    traza = TRAZA_CSV.open("w", encoding="utf-8")
                    traza.write("ts_ms,mano,postura,postura_frame,x,y,tam,nota,estado,descarte\n")
                    print("[traza] GRABANDO. Haz tus gestos y pulsa t otra vez.")
            elif k == ord("c"):
                ruta = CAPTURAS / f"captura_{datetime.now():%Y%m%d_%H%M%S}.jpg"
                cv2.imwrite(str(ruta), frame)
                print(f"[captura] {ruta}")
    finally:
        if traza:
            traza.close()
        cap.release()
        cv2.destroyAllWindows()
        reconocedor.cerrar()
        if len(intervalos) > 30:
            fps_instantaneos = 1 / np.array(intervalos)
            print(f"\n[fps] medio {len(intervalos) / sum(intervalos):.1f}  |  "
                  f"p5 (los peores) {np.percentile(fps_instantaneos, 5):.1f}  |  "
                  f"frames {len(intervalos)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
