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

sys.path.insert(0, str(Path(__file__).resolve().parent))   # para importar cristopher.gestos
from cristopher.gestos import (  # noqa: E402  (el núcleo vive en el paquete; esto es el banco de pruebas)
    CFG, GR_URL, LIMITES, MANO_URL, Diagnostico, Evento, ReconocedorGestos, descargar,
)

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

MANO_PATH = MODELOS / "hand_landmarker.task"
GR_PATH = MODELOS / "gesture_recognizer.task"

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
