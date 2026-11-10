"""Estado de runtime del modo gestos (reconocimiento por webcam).

Flag ON = el hilo de gestos (gestos_hilo.py) abre la cámara compartida y reconoce. Dentro, el
reconocedor tiene su propio INACTIVO/ACTIVO (palma quieta): eso NO vive aquí, lo publica el
hilo por bus.set_gestos. No se persiste: un reinicio lo apaga (como estado_diario).
"""

from __future__ import annotations

_modo_gestos: bool = False


def activar() -> None:
    global _modo_gestos
    _modo_gestos = True


def desactivar() -> None:
    global _modo_gestos
    _modo_gestos = False


def esta_activo() -> bool:
    return _modo_gestos
