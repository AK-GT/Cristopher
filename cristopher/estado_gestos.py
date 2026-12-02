"""Estado de runtime del modo gestos (reconocimiento por webcam) y de su modo cursor.

Flag ON = el hilo de gestos (gestos_hilo.py) abre la cámara compartida y reconoce. Dentro, el
reconocedor tiene su propio INACTIVO/ACTIVO (palma quieta): eso NO vive aquí, lo publica el
hilo por bus.set_gestos. El modo CURSOR (Fase 3: el índice mueve un cursor del HUD y la pinza
hace clic) solo tiene sentido con los gestos encendidos, así que apagar estos lo apaga también.
Nada se persiste: un reinicio lo apaga todo (como estado_diario).
"""

from __future__ import annotations

_modo_gestos: bool = False
_modo_cursor: bool = False   # cursor DENTRO del HUD
_modo_pc: bool = False       # control del PC (ratón y teclas multimedia del sistema); excluyente con el anterior


def activar() -> None:
    global _modo_gestos
    _modo_gestos = True


def desactivar() -> None:
    global _modo_gestos, _modo_cursor, _modo_pc
    _modo_gestos = False
    _modo_cursor = False
    _modo_pc = False


def esta_activo() -> bool:
    return _modo_gestos


def activar_cursor() -> None:
    global _modo_cursor, _modo_pc
    _modo_cursor = True
    _modo_pc = False


def desactivar_cursor() -> None:
    global _modo_cursor
    _modo_cursor = False


def cursor_activo() -> bool:
    return _modo_gestos and _modo_cursor


def activar_pc() -> None:
    global _modo_pc, _modo_cursor
    _modo_pc = True
    _modo_cursor = False


def desactivar_pc() -> None:
    global _modo_pc
    _modo_pc = False


def pc_activo() -> bool:
    return _modo_gestos and _modo_pc
