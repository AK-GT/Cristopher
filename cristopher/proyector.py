"""HUD en el proyector: una segunda ventana del MISMO HUD, en kiosko, en el otro monitor.

Windows trata el proyector como una pantalla más (Win+P -> Extender), así que basta con
lanzar Chrome a pantalla completa en el monitor secundario. Misma URL, mismo servidor y
mismo SSE que la ventana normal; la URL lleva `?proyector=1` para que SOLO esa ventana
cargue el tema de proyección (hud/static/app.js + style.css).

Decisiones que no son obvias:
  - Perfil de Chrome propio (`--user-data-dir`): sin él Chrome reutiliza el proceso del
    perfil por defecto e ignora `--kiosk` y `--window-position`. Efecto colateral bueno: el
    localStorage de esa ventana (disposición de paneles) es independiente de la normal.
  - El estado "¿está activo?" NO se guarda: se deduce buscando los procesos de Chrome con
    ese perfil. Así `desactivar` funciona aunque el HUD se haya reiniciado (el reinicio usa
    os._exit y dejaría huérfana la ventana) y `activar` es idempotente.
  - Sin segundo monitor o sin Chrome falla explícito: no cae al monitor principal ni a
    `webbrowser` (taparía el HUD normal / no haría kiosko).

Este módulo vive aparte de hud/__main__.py a propósito: lo importan las tools, y las tools
las importa el HUD, así que meterlo en el HUD sería un import circular.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import psutil

from cristopher.config import DATA, HUD_PORT, PROYECTOR_MONITOR

PERFIL = DATA / "proyector_chrome"
_ARG_PERFIL = "--user-data-dir="


def chrome_path() -> str | None:
    """Ruta a chrome.exe si está instalado en una ubicación estándar; si no, None."""
    candidatos = [
        Path(os.environ.get("ProgramFiles", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LocalAppData", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    for c in candidatos:
        if c.exists():
            return str(c)
    return None


def segundo_monitor() -> dict | None:
    """Rectángulo (left/top/width/height) del monitor secundario nº PROYECTOR_MONITOR, o
    None. El principal es el que está en el origen (0, 0) del escritorio virtual (las mss
    recientes además lo marcan con `is_primary`)."""
    import mss

    capturador = getattr(mss, "MSS", None) or mss.mss   # mss.mss está obsoleta en las nuevas
    with capturador() as sct:
        secundarios = [m for m in sct.monitors[1:]
                       if not m.get("is_primary", (m["left"], m["top"]) == (0, 0))]
    if 1 <= PROYECTOR_MONITOR <= len(secundarios):
        return secundarios[PROYECTOR_MONITOR - 1]
    return None


def _misma_ruta(a: str, b: Path) -> bool:
    return os.path.normcase(os.path.normpath(a.strip('"'))) == os.path.normcase(os.path.normpath(str(b)))


def _procesos() -> list[psutil.Process]:
    """Procesos de Chrome (principal e hijos) que usan el perfil del proyector."""
    encontrados = []
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            if (p.info["name"] or "").lower() != "chrome.exe":
                continue
            for arg in p.info["cmdline"] or []:
                if arg.startswith(_ARG_PERFIL) and _misma_ruta(arg[len(_ARG_PERFIL):], PERFIL):
                    encontrados.append(p)
                    break
        except psutil.Error:
            continue
    return encontrados


def esta_activo() -> bool:
    return bool(_procesos())


def _cerrar() -> int:
    """Cierra la ventana del proyector. Devuelve cuántos procesos había."""
    procesos = _procesos()
    for p in procesos:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _, vivos = psutil.wait_procs(procesos, timeout=3)
    for p in vivos:
        try:
            p.kill()
        except psutil.Error:
            pass
    return len(procesos)


def activar() -> str:
    chrome = chrome_path()
    if not chrome:
        return ("No encuentro Google Chrome instalado: el HUD del proyector necesita "
                "Chrome para abrirse en modo kiosko.")
    monitor = segundo_monitor()
    if monitor is None:
        return (f"No detecto el monitor secundario nº {PROYECTOR_MONITOR}. Conecta el "
                "proyector y ponlo en modo Extender (Win+P).")
    _cerrar()   # idempotente: nunca dos ventanas de proyector
    PERFIL.mkdir(parents=True, exist_ok=True)
    # +50: un punto en el borde puede caer en el monitor equivocado si los DPI difieren;
    # el kiosko rellena entero el monitor donde cae la ventana.
    subprocess.Popen([
        chrome, "--kiosk", "--new-window", "--no-first-run", "--no-default-browser-check",
        f"{_ARG_PERFIL}{PERFIL}",
        f"--window-position={monitor['left'] + 50},{monitor['top'] + 50}",
        f"http://localhost:{HUD_PORT}/?proyector=1",
    ])
    return f"HUD abierto en el proyector ({monitor['width']}x{monitor['height']})."


def desactivar() -> str:
    return "HUD del proyector cerrado." if _cerrar() else "El HUD no estaba en el proyector."
