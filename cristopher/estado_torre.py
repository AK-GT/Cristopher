"""Estado de runtime del Modo torre (pantalla de la Torre de Control en el HUD).

Gemelo de `estado_calendario.py`: decide si el HUD muestra la pantalla dedicada de
proyectos. Comparte esa pantalla con code, redes y calendario, así que es mutuamente
excluyente con ellos — la exclusión la aplica `pantalla.py`, no este módulo."""

from __future__ import annotations

_modo_torre: bool = False


def activar() -> None:
    global _modo_torre
    _modo_torre = True


def desactivar() -> None:
    global _modo_torre
    _modo_torre = False


def esta_activo() -> bool:
    return _modo_torre
