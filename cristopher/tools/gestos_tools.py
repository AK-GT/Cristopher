"""Herramientas del modo gestos (control del HUD con la mano delante de la webcam).

Mueven el flag de estado_gestos y publican al bus para que el botón ✋ del HUD no mienta
(mismo acoplamiento tools→bus deliberado que voz_tools.py). El reconocimiento en sí vive en
gestos_hilo.py; si la cámara está ocupada o falta el modelo, el hilo lo apaga y lo dice.
"""

from __future__ import annotations

from cristopher import bus, escritorio_gestos, estado_gestos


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


def activar_cursor() -> str:
    """Activa el cursor por gestos: el índice mueve un cursor DENTRO del HUD y pellizcar
    (pulgar con índice) hace clic. Enciende también los gestos si no lo estaban. Úsalo cuando
    el usuario quiera manejar el HUD apuntando con el dedo ('activa el cursor', 'quiero
    pinchar con la mano', 'maneja el HUD con el dedo'). No mueve el ratón del PC, y mientras
    está activo apuntar de lado no cambia de pantalla. Un gesto nunca confirma una acción
    pendiente (envíos, borrados...): eso sigue siendo con el ratón."""
    estado_gestos.activar()
    estado_gestos.activar_cursor()
    bus.set_gestos(True, False)
    bus.set_cursor(True)
    return ("Cursor activado. Abre la mano quieta un segundo para empezar; luego mueve el "
            "índice y pellizca para hacer clic.")


def desactivar_cursor() -> str:
    """Desactiva el cursor por gestos (los gestos siguen activos). Úsalo cuando el usuario
    pida quitar el cursor o dejar de apuntar con el dedo."""
    estado_gestos.desactivar_cursor()
    bus.set_cursor(False)
    return "Cursor desactivado."


def activar_control_pc() -> str:
    """Activa el control del ORDENADOR con gestos de la mano, en segundo plano, con una ventanita de
    tu cámara en una esquina de la pantalla: el índice mueve el ratón del PC, pellizcar hace clic
    (mantenido arrastra), índice y corazón extendidos subiendo/bajando la mano hacen scroll, el
    puño es play/pausa (toque) o minimiza la ventana activa (mantenido 1 s), tres dedos barriendo a un lado cambian de pestaña y el pulgar arriba/abajo sube/baja el volumen. Úsalo cuando el usuario
    quiera manejar el PC con la mano ('activa el control por gestos', 'quiero controlar el
    ordenador con la mano', 'pon la cámara de gestos en la esquina'). NO es el cursor dentro del
    HUD (activar_cursor) ni los gestos sueltos del HUD (activar_gestos). Solo actúa tras abrir
    la mano quieta un segundo y Ctrl+F3 lo corta todo. No escribe texto."""
    return escritorio_gestos.activar_modo()


def desactivar_control_pc() -> str:
    """Desactiva el control del PC por gestos y cierra la ventanita de la cámara ('quita el
    control por gestos', 'ya no quiero controlar el PC con la mano')."""
    return escritorio_gestos.desactivar_modo()
