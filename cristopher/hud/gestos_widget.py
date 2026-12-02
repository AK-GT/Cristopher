"""Ventanita flotante del control del PC por gestos: tu cámara con la mano y el gesto detectado,
siempre visible en una esquina y encima de las demás aplicaciones (pywebview, sin marco).

Apunta a `/gestos_widget.html` del HUD que ya esté corriendo y vive en su PROPIO proceso (mismo
motivo que widget_flotante.py: `webview.start()` bloquea el hilo que lo llama). El
reconocimiento NO está aquí: corre en el servidor del HUD (gestos_hilo.py) y no depende de que haya
ninguna pestaña ni esta ventana abierta; esta solo muestra el stream `/gestos/preview`.

Se cierra sola cuando el modo se apaga o el HUD deja de responder. Lo decide ESTE proceso sondeando
`/estado` (no el JavaScript de la página: el puente JS→Python de pywebview no es de fiar para cerrar).

Uso:
  python -m cristopher.hud.gestos_widget
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from cristopher.config import DATA, HUD_PORT, ROOT

ANCHO, ALTO = 300, 270
MARGEN = 16
FALLOS_MAX = 10            # sondeos fallidos (0,5 s cada uno) antes de darse por vencido con el HUD
APAGADO_MAX = 4            # sondeos seguidos con el modo apagado antes de cerrarse (no es un parpadeo)

_PID = DATA / "gestos" / "widget.pid"
_POS = DATA / "gestos" / "widget_pos.json"


def _hud_vivo() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", HUD_PORT), timeout=0.5):
            return True
    except OSError:
        return False


def _estado_hud() -> dict | None:
    """`/estado` del HUD vivo, o None si no responde."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{HUD_PORT}/estado", timeout=1.5) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def _posicion_por_defecto() -> tuple[int, int]:
    """Esquina inferior derecha del ÁREA DE TRABAJO (descontada la barra de tareas)."""
    import ctypes
    from ctypes import wintypes

    area = wintypes.RECT()
    if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):   # SPI_GETWORKAREA
        return (area.right - ANCHO - MARGEN, area.bottom - ALTO - MARGEN)
    u = ctypes.windll.user32
    return (u.GetSystemMetrics(0) - ANCHO - MARGEN, u.GetSystemMetrics(1) - ALTO - MARGEN - 48)


def _cargar_posicion() -> tuple[int, int]:
    try:
        d = json.loads(_POS.read_text(encoding="utf-8"))
        return int(d["x"]), int(d["y"])
    except (OSError, ValueError, KeyError, TypeError):
        return _posicion_por_defecto()


def _guardar_posicion(x: int, y: int) -> None:
    try:
        _POS.parent.mkdir(parents=True, exist_ok=True)
        _POS.write_text(json.dumps({"x": int(x), "y": int(y)}), encoding="utf-8")
    except OSError:
        pass


def _pid_guardado() -> int | None:
    try:
        return int(_PID.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _proceso_vivo(pid: int) -> bool:
    try:
        import psutil
        return psutil.pid_exists(pid)
    except Exception:
        return False


class _Api:
    """Puente JS→Python: una ventana `frameless` no trae el botón de cerrar de Windows."""

    def __init__(self) -> None:
        self.window = None

    def cerrar(self) -> None:
        if self.window:
            self.window.destroy()


def lanzar() -> None:
    """Abre la ventanita contra el HUD ya en marcha. BLOQUEA: solo desde un proceso propio."""
    if not _hud_vivo():
        raise RuntimeError(f"El HUD no está corriendo en el puerto {HUD_PORT}. Arráncalo: python -m cristopher")
    import webview

    webview.settings["DRAG_REGION_DIRECT_TARGET_ONLY"] = True   # solo arrastra la franja, no la imagen
    x, y = _cargar_posicion()
    api = _Api()
    window = webview.create_window(
        "CRISTOPHER · gestos", url=f"http://localhost:{HUD_PORT}/gestos_widget.html",
        width=ANCHO, height=ALTO, x=x, y=y,
        frameless=True, on_top=True, easy_drag=True, js_api=api,
    )
    api.window = window
    ultima = [x, y]
    detenido = threading.Event()

    ultimo_guardado = [0.0]

    def _on_moved(x_, y_):
        try:
            ultima[0], ultima[1] = x_, y_
            if time.monotonic() - ultimo_guardado[0] > 1.0:     # a lo sumo una vez por segundo
                ultimo_guardado[0] = time.monotonic()
                _guardar_posicion(x_, y_)
        except Exception:
            pass

    def _on_closed():
        # try/except total a propósito: una excepción aquí puede dejar colgado el proceso
        # aunque la ventana ya no se vea (mismo gotcha que widget_flotante.py).
        try:
            detenido.set()
            _guardar_posicion(*ultima)
            _PID.unlink(missing_ok=True)
        except Exception:
            pass

    window.events.moved += _on_moved
    window.events.closed += _on_closed

    def _vigilar():
        fallos = apagados = 0
        while not detenido.is_set():
            time.sleep(0.5)
            estado = _estado_hud()
            if estado is None:
                fallos += 1
                if fallos >= FALLOS_MAX:
                    break
                continue
            fallos = 0
            g = estado.get("gestos") or {}
            apagados = 0 if (g.get("activo") and g.get("pc")) else apagados + 1
            if apagados >= APAGADO_MAX:
                break
        try:
            window.destroy()
        except Exception:
            pass

    threading.Thread(target=_vigilar, daemon=True).start()
    webview.start()


def _pythonw() -> str:
    exe = Path(sys.executable)
    pw = exe.with_name("pythonw.exe")
    return str(pw if pw.exists() else exe)


def cerrar_proceso() -> int:
    """Cierra la ventanita (todos sus procesos). La usa el HUD cuando se pulsa su ✕: el puente
    JS→Python de pywebview (`js_api`) no respondía, HTTP sí. Devuelve cuántos procesos cerró."""
    import psutil
    mios = []
    for p in psutil.process_iter(["cmdline"]):
        try:
            if any(a == "cristopher.hud.gestos_widget" for a in (p.info["cmdline"] or [])):
                mios.append(p)
        except psutil.Error:
            continue
    for p in mios:
        try:
            p.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs(mios, timeout=3)
    _PID.unlink(missing_ok=True)
    return len(mios)


def lanzar_proceso() -> None:
    """Lanza la ventanita como proceso desacoplado. PID-guard: si ya hay una viva, no abre otra."""
    pid = _pid_guardado()
    if pid is not None and _proceso_vivo(pid):
        return
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0     # DETACHED_PROCESS | NEW_PROCESS_GROUP
    proc = subprocess.Popen([_pythonw(), "-m", "cristopher.hud.gestos_widget"], cwd=str(ROOT), creationflags=flags)
    try:
        _PID.parent.mkdir(parents=True, exist_ok=True)
        _PID.write_text(str(proc.pid), encoding="utf-8")
    except OSError:
        pass


if __name__ == "__main__":
    try:
        lanzar()
    except RuntimeError as exc:
        if sys.stdout is not None:         # bajo pythonw no hay stdout
            print(f"[gestos_widget] {exc}")
        sys.exit(1)
