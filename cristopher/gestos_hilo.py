"""Hilo del modo gestos: cámara compartida -> reconocedor -> acciones del HUD.

Mientras `estado_gestos` esté activo toma un préstamo de la webcam (camara.py), voltea cada
frame (espejo), lo pasa al ReconocedorGestos y despacha los eventos a `acciones`, un dict
{tipo_de_evento: función sin argumentos} que pone quien arranca el hilo (hud/__main__.py):
los gestos solo llaman a lo que YA hacen los botones, y ninguno toca el gate §9.

Si algo falla (sin modelo, cámara ocupada, señal perdida) se apaga el modo y se dice por el bus:
nunca se queda "activado" sin reconocer nada.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from cristopher import bus, camara, estado_gestos
from cristopher.config import DATA

MODELO = DATA / "gestos" / "modelos" / "hand_landmarker.task"
_PAUSA_S = 0.005           # solo para no saturar un núcleo; el ritmo real lo marca MediaPipe (~60 ms/frame)
_REINTENTO_S = 0.3         # sondeo del flag mientras el modo está apagado


# --- Vista de tu propia cámara en el HUD (para ver QUÉ está detectando) -------------
# Mismo patrón que la del Modo Seguro: stream MJPEG bajo demanda. Solo se dibuja y se
# codifica JPEG mientras haya algún suscriptor (recuadro visible), si no, coste cero.
_PREV_LOCK = threading.Lock()
_prev_subs = 0
_prev_jpg: bytes | None = None

_CONEXIONES = (
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
    (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18),
    (18, 19), (19, 20), (0, 17),
)
_VERDE, _ROJO, _GRIS, _AMBAR, _BLANCO = (80, 220, 100), (60, 60, 240), (150, 150, 150), (60, 210, 240), (245, 245, 245)


def preview_conectar() -> None:
    global _prev_subs
    with _PREV_LOCK:
        _prev_subs += 1


def preview_desconectar() -> None:
    global _prev_subs
    with _PREV_LOCK:
        _prev_subs = max(0, _prev_subs - 1)


def _hay_preview() -> bool:
    with _PREV_LOCK:
        return _prev_subs > 0


def obtener_preview_jpg() -> bytes | None:
    with _PREV_LOCK:
        return _prev_jpg


def _texto(img, s, org, color=_BLANCO, escala=0.5, grosor=1) -> None:
    import cv2
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, escala, (0, 0, 0), grosor + 2, cv2.LINE_AA)
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, escala, color, grosor, cv2.LINE_AA)


def _publicar_preview(frame, diag, ultimo: tuple[str, float] | None) -> None:
    """Dibuja sobre una COPIA del frame (ya en espejo): esqueleto de la mano, estado, postura
    vista, gesto candidato con su barra, motivo de descarte y el último evento disparado."""
    global _prev_jpg
    import cv2

    img = frame.copy()
    activo = diag.estado == "ACTIVO"
    if diag.mano and diag.puntos is not None:
        p = diag.puntos.astype(int)
        for a, b in _CONEXIONES:
            cv2.line(img, tuple(p[a]), tuple(p[b]), _VERDE if activo else _GRIS, 2, cv2.LINE_AA)
        for x, y in p:
            cv2.circle(img, (int(x), int(y)), 3, _BLANCO, -1)
    h, w = img.shape[:2]
    cv2.rectangle(img, (0, 0), (w, 30), (0, 0, 0), -1)
    _texto(img, "ESCUCHANDO" if activo else "EN ESPERA (palma quieta 1 s)", (8, 21),
           _VERDE if activo else _GRIS, 0.6, 2)
    cv2.rectangle(img, (0, h - 56), (w, h), (20, 20, 20), -1)
    _texto(img, f"vista: {diag.postura if diag.mano else 'sin mano'}", (8, h - 36))
    if diag.candidato:
        _texto(img, f"{diag.candidato}", (8, h - 14), _AMBAR)
        cv2.rectangle(img, (150, h - 24), (w - 10, h - 12), (70, 70, 70), -1)
        cv2.rectangle(img, (150, h - 24), (150 + int((w - 160) * min(1.0, diag.progreso)), h - 12), _VERDE, -1)
    elif diag.descarte:
        _texto(img, diag.descarte[:48], (8, h - 14), _ROJO, 0.45)
    if ultimo and time.monotonic() - ultimo[1] <= 1.2:
        (tw, th), _ = cv2.getTextSize(ultimo[0], cv2.FONT_HERSHEY_SIMPLEX, 1.1, 3)
        org = ((w - tw) // 2, (h + th) // 2)
        cv2.rectangle(img, (org[0] - 10, org[1] - th - 10), (org[0] + tw + 10, org[1] + 10), (0, 0, 0), -1)
        _texto(img, ultimo[0], org, _VERDE, 1.1, 3)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 65])
    if ok:
        with _PREV_LOCK:
            _prev_jpg = buf.tobytes()


def _despachar(ev, acciones: dict[str, Callable[[], object]]) -> None:
    bus.add_alerta(1, f"✋ gesto: {ev.tipo}")
    accion = acciones.get(ev.tipo)
    if accion is None:
        return
    try:
        accion()
    except Exception as exc:
        bus.log("error", f"gestos: falló la acción de {ev.tipo} ({exc})")


def _indice_camara() -> int:
    from cristopher import seguro
    return int(seguro._leer_config()["camara_indice"])   # la misma cámara que el Modo Seguro


def _sesion(acciones: dict[str, Callable[[], object]]) -> None:
    import cv2

    from cristopher.gestos import CFG, MANO_URL, ReconocedorGestos, descargar

    if not descargar(MANO_URL, MODELO, "hand_landmarker.task (~8 MB)"):
        raise RuntimeError("no se pudo descargar el modelo de la mano (hand_landmarker.task)")
    reconocedor = ReconocedorGestos(CFG, MODELO)
    cam = camara.abrir(_indice_camara())
    try:
        if not cam.isOpened():
            raise RuntimeError("no se pudo abrir la webcam (¿otra app la tiene, Zoom/Teams/Meet?)")
        bus.set_gestos(True, False)
        bus.log("info", "gestos: reconociendo (palma abierta quieta 1 s para activar)")
        t0 = time.monotonic()
        escuchando = False
        ultimo: tuple[str, float] | None = None
        n = 0
        while estado_gestos.esta_activo():
            ok, frame = cam.read()
            if not ok:
                raise RuntimeError("se perdió la señal de la webcam")
            frame = cv2.flip(frame, 1)   # espejo ANTES de reconocer: derecha = tu derecha
            for ev in reconocedor.procesar(frame, int((time.monotonic() - t0) * 1000)):
                ultimo = (ev.tipo, time.monotonic())
                _despachar(ev, acciones)
            n += 1
            if n % 2 == 0 and _hay_preview():      # ~10 fps de vista; con el recuadro cerrado, nada
                _publicar_preview(frame, reconocedor.diag, ultimo)
            ahora = reconocedor.estado == "ACTIVO"
            if ahora != escuchando:
                escuchando = ahora
                bus.set_gestos(True, escuchando)
            time.sleep(_PAUSA_S)
    finally:
        global _prev_jpg
        with _PREV_LOCK:
            _prev_jpg = None          # un recuadro abierto después no debe mostrar un frame congelado
        cam.release()
        reconocedor.cerrar()


def hilo_gestos(acciones: dict[str, Callable[[], object]]) -> None:
    """Bucle del hilo daemon: duerme mientras el modo está apagado y no muere nunca."""
    while True:
        try:
            if not estado_gestos.esta_activo():
                time.sleep(_REINTENTO_S)
                continue
            _sesion(acciones)
            bus.set_gestos(False, False)    # apagado por el usuario: cámara ya liberada
        except Exception as exc:
            estado_gestos.desactivar()
            bus.set_gestos(False, False)
            bus.log("error", f"gestos: {exc}")
            bus.add_alerta(2, f"Gestos desactivados: {exc}")
            time.sleep(1)
