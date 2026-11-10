"""Webcam compartida: UN dueño del `VideoCapture`, varios consumidores con "préstamos".

En Windows (CAP_DSHOW) la cámara es de uso exclusivo: dos consumidores no pueden abrirla a
la vez. Antes el Modo Seguro era el único dueño y leía a ~4 fps; los gestos necesitan >=20 fps
y deben funcionar con el Modo Seguro apagado. Aquí un hilo lee a la velocidad nativa (~30 fps)
mientras haya al menos un préstamo y cierra la cámara al soltar el último.

`abrir(indice)` devuelve un objeto con la parte de la API de `cv2.VideoCapture` que ya usa
seguro.py (`isOpened`, `read`, `set`, `release`), para sustituir `cv2.VideoCapture(...)` sin
tocar el resto de ese código. `read()` devuelve una COPIA del último frame (sin espejo, BGR).
"""

from __future__ import annotations

import threading
import time

import numpy as np

_ESPERA_PRIMER_FRAME_S = 6.0

_LOCK = threading.RLock()
_prestamos = 0
_hilo: threading.Thread | None = None
_frame: np.ndarray | None = None
_viva = False            # el hilo tiene la cámara abierta y entrega frames


def _bucle(indice: int) -> None:
    global _frame, _viva
    import cv2

    cap = cv2.VideoCapture(indice, cv2.CAP_DSHOW)
    try:
        if not cap.isOpened():
            return
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        while True:
            with _LOCK:
                if _prestamos <= 0:
                    return
            ok, frame = cap.read()      # bloquea al ritmo de la cámara
            if not ok:
                return
            with _LOCK:
                _frame = frame
                _viva = True
    finally:
        cap.release()
        with _LOCK:
            _viva = False
            _frame = None


class Prestamo:
    """Un consumidor de la cámara. Soltarlo (`release`) es obligatorio."""

    def __init__(self) -> None:
        self._suelto = False

    def isOpened(self) -> bool:
        with _LOCK:
            return not self._suelto and _viva

    def read(self) -> tuple[bool, np.ndarray | None]:
        with _LOCK:
            if self._suelto or not _viva or _frame is None:
                return False, None
            return True, _frame.copy()

    def set(self, *_args) -> bool:
        return True     # la resolución la fija el dueño; existe por compatibilidad con VideoCapture

    def release(self) -> None:
        global _prestamos
        with _LOCK:
            if self._suelto:
                return
            self._suelto = True
            _prestamos -= 1


def abrir(indice: int = 0) -> Prestamo:
    """Pide la cámara. Si no se pudo abrir, el préstamo devuelto tiene `isOpened() == False`
    (mismo contrato que `cv2.VideoCapture`): el llamante decide cómo avisar."""
    global _prestamos, _hilo
    with _LOCK:
        _prestamos += 1
        if _hilo is None or not _hilo.is_alive():
            _hilo = threading.Thread(target=_bucle, args=(indice,), daemon=True, name="camara")
            _hilo.start()
        prestamo = Prestamo()
    limite = time.monotonic() + _ESPERA_PRIMER_FRAME_S
    while time.monotonic() < limite:
        with _LOCK:
            if _viva:
                return prestamo
        if not _hilo.is_alive():    # no abrió o falló: no hay nada que esperar
            break
        time.sleep(0.02)
    return prestamo
