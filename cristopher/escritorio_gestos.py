"""Salida al SISTEMA del modo "control del PC por gestos": ratón, rueda, multimedia y volumen.

Las órdenes son del propio usuario (su mano), no del modelo, así que no pasan por el gate §9
ni por los guardarraíles del Control Total (decisión expresa del usuario: sin veto por ventana).
Los frenos son: el reconocedor solo actúa en ACTIVO (palma quieta), el kill-switch global
(Ctrl+F3) que consulta CADA primitiva del driver, y que un botón pulsado se suelta SIEMPRE.

Todo pasa por `control_total.driver` (pynput + auditoría), salvo el volumen, que usa pycaw como
la tool `volumen_sistema`. No escribe texto y las únicas teclas que pulsa son la multimedia
(play/pausa) y Ctrl+AvPág / Ctrl+RePág (siguiente / anterior pestaña, con tres dedos barriendo).
Con el puño mantenido 1 s minimiza la ventana activa (API de Windows, sin atajos).
"""

from __future__ import annotations

import ctypes

from cristopher.control_total import driver, killswitch
from cristopher.control_total.driver import ControlDetenido

__all__ = ["ControlDetenido", "iniciar", "mover", "clic", "boton", "scroll", "play_pausa",
           "volumen", "soltar_todo", "kill_switch_disparado"]

_pantalla: tuple[int, int] = (1920, 1080)


def iniciar() -> None:
    """Prepara una sesión de control del PC. Idempotente y barato."""
    global _pantalla
    # DPI-aware ANTES de leer la pantalla o mover nada: si no, Windows virtualiza las
    # coordenadas del proceso y el cursor cae en el sitio equivocado con escalado > 100 %.
    # El servidor del HUD no tiene GUI propia (las ventanas viven en otros procesos), así que
    # fijarlo aquí no afecta a nada más. Falla si ya estaba fijado: es lo esperado.
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    _pantalla = (ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1))
    killswitch.iniciar_killswitch()
    # Lo enciende el usuario a propósito: un disparo anterior no debe dejarlo bloqueado.
    killswitch.reset()


def kill_switch_disparado() -> bool:
    return killswitch.disparado()


def mover(nx: float, ny: float) -> None:
    """Cursor del sistema a (nx, ny) en 0..1 de la pantalla principal. No audita (~20 Hz)."""
    w, h = _pantalla
    driver.mover_raton(int(nx * (w - 1)), int(ny * (h - 1)), auditar=False)


def clic() -> None:
    driver.clic("izquierdo")


def boton(accion: str) -> None:
    """'abajo' / 'arriba' del botón izquierdo (arrastrar)."""
    driver.boton_raton(accion, "izquierdo")


def scroll(cantidad: int) -> None:
    """Rueda: positivo = hacia arriba."""
    if cantidad:
        driver.scroll(int(cantidad))


def play_pausa() -> None:
    driver.pulsar_tecla("<media_play_pause>")


def pestana(paso: int) -> None:
    """Siguiente (+1) o anterior (-1) pestaña de la ventana activa: Ctrl+AvPág / Ctrl+RePág, que
    valen en Chrome, VS Code, el terminal y la mayoría de apps con pestañas."""
    driver.pulsar_tecla("<ctrl>+<page_down>" if paso > 0 else "<ctrl>+<page_up>")


# Ventanas del shell que no tiene sentido minimizar (minimizar el escritorio o la barra de tareas
# sería un no-op raro) y la propia ventanita de la cámara, que debe seguir a la vista.
_NO_MINIMIZAR = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
_VENTANITA = "CRISTOPHER · gestos"


def _info(hwnd) -> tuple[str, str]:
    u = ctypes.windll.user32
    clase = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, clase, 256)
    largo = u.GetWindowTextLengthW(hwnd)
    titulo = ctypes.create_unicode_buffer(largo + 1)
    u.GetWindowTextW(hwnd, titulo, largo + 1)
    return clase.value, titulo.value


def _es_candidata(hwnd) -> bool:
    """¿Es una ventana de aplicación visible, sin minimizar y que tenga sentido minimizar?"""
    u = ctypes.windll.user32
    if not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
        return False
    if u.GetWindow(hwnd, 4):                                  # GW_OWNER: diálogos con dueño, no
        return False
    if u.GetWindowLongW(hwnd, -20) & 0x80:                    # WS_EX_TOOLWINDOW
        return False
    oculta = ctypes.c_int(0)                                  # ventanas "cloaked" (UWP en segundo plano)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(oculta), 4)
    if oculta.value:
        return False
    clase, titulo = _info(hwnd)
    return bool(titulo) and clase not in _NO_MINIMIZAR and not titulo.startswith(_VENTANITA) \
        and titulo != "Program Manager"


def _ventana_objetivo() -> int:
    """La ventana a minimizar: la ACTIVA, y si ya está minimizada (o es el escritorio o la barra de
    tareas) la visible que esté más arriba en la pila. Hace falta lo segundo porque, tras minimizar,
    Windows deja como "activa" la ventana recién minimizada: sin esto el segundo puño minimizaba la
    misma otra vez y no pasaba nada."""
    u = ctypes.windll.user32
    hwnd = u.GetForegroundWindow()
    if hwnd and _es_candidata(hwnd):
        return hwnd
    encontrada: list[int] = []
    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(h, _lparam):
        if _es_candidata(h):
            encontrada.append(h)
            return False                                      # EnumWindows va de arriba abajo: la primera vale
        return True

    u.EnumWindows(enum_proc(_cb), 0)
    return encontrada[0] if encontrada else 0


def minimizar_ventana() -> str:
    """Minimiza la ventana activa (ver _ventana_objetivo), sea Chrome, VS Code o lo que sea. Se usa
    ShowWindow en vez de un atajo (Ctrl+W solo cierra pestañas y depende de cada app). Pasa por el
    kill-switch y queda en la auditoría. Devuelve el título minimizado ('' si no hizo nada)."""
    hwnd = _ventana_objetivo()
    if not hwnd:
        driver._registrar("minimizar_ventana", {}, "ignorada: no hay ventana que minimizar")
        return ""
    clase, titulo = _info(hwnd)
    detalle = {"clase": clase, "titulo": titulo[:40]}
    driver._verificar("minimizar_ventana", detalle)
    ctypes.windll.user32.ShowWindow(hwnd, 6)                  # SW_MINIMIZE
    driver._registrar("minimizar_ventana", detalle, "ok")
    return titulo


def volumen(paso: int) -> str:
    """Volumen maestro del sistema +/-: mismo mecanismo (pycaw) que la tool volumen_sistema."""
    from cristopher.tools.control_pc_tools import volumen_sistema
    return volumen_sistema("subir" if paso > 0 else "bajar")


def soltar_todo() -> None:
    """Suelta cualquier botón pulsado, incluso con el kill-switch disparado (ver driver)."""
    try:
        driver.soltar_botones()
    except Exception:
        pass


# --- Encender / apagar el modo completo (lo comparten el botón del HUD y las tools) --------
def activar_modo() -> str:
    """Enciende los gestos + el control del PC y abre la ventanita de la esquina."""
    from cristopher import bus, estado_gestos
    estado_gestos.activar()
    estado_gestos.activar_pc()
    bus.set_gestos(True, False)
    bus.set_pc(True)
    try:
        from cristopher.hud import gestos_widget
        gestos_widget.lanzar_proceso()
    except Exception as exc:
        bus.log("error", f"gestos: no se pudo abrir la ventanita ({exc})")
        return f"Control del PC activado, pero no pude abrir la ventanita de la cámara ({exc})."
    return ("Control del PC por gestos activado. Abre la mano quieta un segundo frente a la cámara "
            "para empezar; Ctrl+F3 lo corta todo al instante.")


def desactivar_modo() -> str:
    """Apaga el control del PC y los gestos (la ventanita se cierra sola al ver el modo apagado)."""
    from cristopher import bus, estado_gestos
    estado_gestos.desactivar_pc()
    estado_gestos.desactivar()
    bus.set_gestos(False, False)
    return "Control del PC por gestos desactivado."
