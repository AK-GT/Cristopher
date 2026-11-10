"""Herramientas del modo gestos (control del HUD con la mano delante de la webcam).

Mueven el flag de estado_gestos y publican al bus para que el botón ✋ del HUD no mienta
(mismo acoplamiento tools→bus deliberado que voz_tools.py). El reconocimiento en sí vive en
gestos_hilo.py; si la cámara está ocupada o falta el modelo, el hilo lo apaga y lo dice.
"""

from __future__ import annotations

from cristopher import bus, estado_gestos


def activar_gestos() -> str:
    """Activa el control por gestos de la mano con la webcam: palma abierta quieta ~1 s
    para activar; luego apuntar con el índice a izquierda/derecha cambia de pantalla del
    HUD, el puño pausa o reanuda la música y el pulgar arriba/abajo cambia de canción.
    Úsalo cuando el usuario pida controlar el HUD con gestos o con la mano ('activa los
    gestos', 'quiero manejarlo con la mano'). No envía nada ni confirma nada por sí solo."""
    estado_gestos.activar()
    bus.set_gestos(True, False)
    return ("Gestos activados. Abre la mano frente a la cámara y mantenla quieta un segundo "
            "para activar el control.")


def desactivar_gestos() -> str:
    """Desactiva el control por gestos y libera la webcam. Úsalo cuando el usuario pida
    dejar de usar gestos ('quita los gestos', 'ya no quiero gestos')."""
    estado_gestos.desactivar()
    bus.set_gestos(False, False)
    return "Gestos desactivados."
