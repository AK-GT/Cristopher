"""Estado de runtime de CRISTOPHER (Fase 6).

`modo_voz` decide si la respuesta se habla (TTS) y si las trazas de pensamiento se
ocultan. Es mutable en caliente: el usuario puede activarlo/desactivarlo por intención
(herramientas activar_modo_voz / desactivar_modo_voz) sin reiniciar.
"""

from __future__ import annotations

from cristopher.config import MODO_SALIDA

_modo_voz: bool = MODO_SALIDA == "voz"


def activar() -> None:
    global _modo_voz
    _modo_voz = True


def desactivar() -> None:
    global _modo_voz
    _modo_voz = False


def esta_activo() -> bool:
    return _modo_voz


# Turno en curso disparado desde el móvil (WhatsApp): nadie está delante del PC, así
# que las tools que abren algo en pantalla (enlace_abrir) devuelven el enlace en su
# lugar. Lo pone hud/__main__.py::_procesar al empezar el turno y lo quita al acabar.
_turno_remoto: bool = False


def set_turno_remoto(valor: bool) -> None:
    global _turno_remoto
    _turno_remoto = valor


def es_turno_remoto() -> bool:
    return _turno_remoto
