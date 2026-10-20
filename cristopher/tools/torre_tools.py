"""Herramientas de la Torre de Control (proyectos y sus conversaciones de Claude).

Un proyecto es un frente abierto con estado, siguiente paso y enlaces (chats de
claude.ai, sesiones de Claude Code, repos) — distinto de una tarea (algo que hacer) o
una nota. Persistencia en `cristopher.torre`. Sin gate de confirmación salvo
`proyecto_borrar` (pierde todos sus enlaces y archivos de golpe): son datos locales.

Los archivos se COPIAN dentro de data/torre/ (`archivo_guardar`). Para leerlos no hay
tool propia: `torre_ver` da la ruta de cada uno y el modelo encadena `read_file` /
`resumir_documento`, que ya leen PDF, imágenes, .docx y texto.

Ver, crear y guardar enlaces abren ELLAS MISMAS la pantalla de la torre en el HUD
(`mostrar`), como hacen las tools de calendario: sin gastar un paso del bucle en abrirla.
"""

from __future__ import annotations

import os
import webbrowser
from pathlib import Path

from cristopher import estado
from cristopher.config import MODO_SERVIDOR
from cristopher.torre import ESTADOS, MAX_ARCHIVO, get_torre, tipo_enlace

_ICONOS = {"activo": "🟢", "pausa": "🟡", "bloqueado": "🔴", "terminado": "⚪"}


def mostrar() -> None:
    """Abre la pantalla de la torre en el HUD. Nunca debe tumbar la tool que la llama:
    si el HUD no está, el bus simplemente no tiene oyentes."""
    try:
        from cristopher import pantalla
        pantalla.activar("torre")
    except Exception:
        pass


def _fmt_enlace(e: dict) -> str:
    estrella = "★ " if e["principal"] else ""
    titulo = e["titulo"] or e["url"]
    nota = f" — {e['nota']}" if e["nota"] else ""
    return f"  {estrella}[{tipo_enlace(e['url'])}] {titulo}{nota}\n    {e['url']}"


def _tamano(n: int) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, n // 1024)} KB"


def _fmt_archivo(a: dict) -> str:
    return f"  #{a['id']} {a['nombre']} ({a['mime']}, {_tamano(a['bytes'])})\n    {a['ruta_absoluta']}"


def _remoto() -> bool:
    """Desde el móvil (WhatsApp) o sin PC delante, abrir algo aquí no lo vería nadie."""
    return MODO_SERVIDOR or estado.es_turno_remoto()


def torre_ver(proyecto: str = "") -> str:
    """Resumen de todos los proyectos, o detalle de uno con sus enlaces.

    Args:
        proyecto: nombre del proyecto (vacío = todos).
    """
    torre = get_torre()
    mostrar()
    if not (proyecto or "").strip():
        proyectos = torre.listar()
        if not proyectos:
            return "La torre de control está vacía: no hay proyectos guardados."
        lineas = []
        for p in proyectos:
            sig = p["siguiente"] or "sin siguiente paso"
            principal = " · con conversación principal" if p["con_principal"] else ""
            lineas.append(
                f"{_ICONOS.get(p['estado'], '•')} {p['nombre']} [{p['estado']}] — {sig} "
                f"({p['n_enlaces']} enlaces{principal}, {p['n_archivos']} archivos)"
            )
        return "\n".join(lineas)
    try:
        pid, _ = torre.resolver(proyecto)
    except ValueError as exc:
        return f"ERROR: {exc}"
    p = torre.proyecto(pid)
    enlaces = torre.enlaces(pid)
    archivos = torre.archivos(pid)
    partes = [
        f"{_ICONOS.get(p['estado'], '•')} {p['nombre']} [{p['estado']}]\n"
        f"Siguiente paso: {p['siguiente'] or '(sin definir)'}"
    ]
    partes.append("Enlaces:\n" + "\n".join(_fmt_enlace(e) for e in enlaces) if enlaces
                  else "Sin enlaces guardados.")
    if archivos:
        partes.append("Archivos (para leer uno, read_file o resumir_documento con su ruta):\n"
                      + "\n".join(_fmt_archivo(a) for a in archivos))
    else:
        partes.append("Sin archivos guardados.")
    return "\n".join(partes)


def proyecto_guardar(nombre: str, estado: str = "", siguiente: str = "") -> str:
    """Crea un proyecto o actualiza su estado / siguiente paso.

    Args:
        nombre: nombre del proyecto.
        estado: activo, pausa, bloqueado o terminado (vacío = no cambiar).
        siguiente: siguiente paso concreto (vacío = no cambiar).
    """
    nombre = (nombre or "").strip()
    if not nombre:
        return "ERROR: falta el nombre del proyecto."
    est = (estado or "").strip().lower()
    if est and est not in ESTADOS:
        return f"ERROR: estado {estado!r} no válido. Usa uno de: {', '.join(ESTADOS)}"
    creado, real = get_torre().guardar_proyecto(nombre, est, (siguiente or "").strip())
    mostrar()
    return f"Proyecto '{real}' {'creado' if creado else 'actualizado'}.\n" + torre_ver(real)


def proyecto_borrar(nombre: str) -> str:
    """Borra un proyecto y todos sus enlaces (pide confirmación).

    Args:
        nombre: nombre del proyecto.
    """
    from cristopher.tools import google_tools

    torre = get_torre()
    try:
        pid, real = torre.resolver(nombre)
    except ValueError as exc:
        return f"ERROR: {exc}"
    n, m = len(torre.enlaces(pid)), len(torre.archivos(pid))
    if not google_tools._confirm(
        f"¿Borrar el proyecto '{real}' de la torre, con sus {n} enlaces y {m} archivos?\n"
    ):
        return f"Cancelado: el proyecto '{real}' sigue en la torre."
    torre.borrar_proyecto(pid)
    return f"Proyecto '{real}' borrado junto con {n} enlaces y {m} archivos."


def enlace_guardar(
    proyecto: str, url: str, titulo: str = "", nota: str = "", principal: bool = False
) -> str:
    """Guarda un enlace (conversación, sesión, repo…) en un proyecto.

    Args:
        proyecto: nombre del proyecto.
        url: enlace http(s).
        titulo: título corto.
        nota: en qué punto se quedó.
        principal: si es la conversación a la que lleva "continúa con X".
    """
    url = (url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return f"ERROR: {url[:80]!r} no es un enlace http(s); no se guarda."
    torre = get_torre()
    try:
        pid, real = torre.resolver(proyecto)
    except ValueError as exc:
        return f"ERROR: {exc}"
    nuevo = torre.guardar_enlace(pid, url, (titulo or "").strip(), (nota or "").strip(), bool(principal))
    mostrar()
    que = "guardado" if nuevo else "ya estaba; actualizado"
    extra = " como conversación principal" if principal else ""
    return f"Enlace {que} en '{real}'{extra}: [{tipo_enlace(url)}] {titulo or url}"


def enlace_borrar(proyecto: str, url_o_titulo: str) -> str:
    """Quita un enlace de un proyecto.

    Args:
        proyecto: nombre del proyecto.
        url_o_titulo: la URL exacta o parte del título/nota.
    """
    torre = get_torre()
    try:
        pid, real = torre.resolver(proyecto)
    except ValueError as exc:
        return f"ERROR: {exc}"
    e = torre.borrar_enlace(pid, url_o_titulo)
    if e is None:
        return f"No hay ningún enlace '{url_o_titulo}' en '{real}'."
    return f"Enlace quitado de '{real}': {e['titulo'] or e['url']}"


def enlace_abrir(proyecto: str, conversacion: str = "") -> str:
    """Abre en el navegador la conversación principal de un proyecto (u otra por título).

    Args:
        proyecto: nombre del proyecto.
        conversacion: parte del título de otra conversación (vacío = la principal).
    """
    torre = get_torre()
    try:
        pid, real = torre.resolver(proyecto)
    except ValueError as exc:
        return f"ERROR: {exc}"
    e = torre.enlace_para_abrir(pid, conversacion)
    if e is None and conversacion:
        # No es una conversación: quizá es uno de sus archivos ("abre el PDF de X").
        a = torre.buscar_archivo(pid, conversacion)
        if a is not None:
            if _remoto():
                return f"No abro nada en el PC (no estás delante). '{a['nombre']}' de {real} está en:\n{a['ruta_absoluta']}"
            try:
                os.startfile(a["ruta_absoluta"])
            except Exception as exc:
                return f"ERROR al abrir {a['nombre']} ({exc}). Ruta: {a['ruta_absoluta']}"
            return f"Abierto el archivo '{a['nombre']}' de {real}."
    if e is None:
        if conversacion:
            return f"No hay ninguna conversación ni archivo '{conversacion}' en '{real}'.\n" + torre_ver(real)
        return f"El proyecto '{real}' no tiene enlaces guardados."
    titulo = e["titulo"] or e["url"]
    if _remoto():
        return f"No abro nada en el PC (no estás delante). Enlace de '{real}' — {titulo}:\n{e['url']}"
    try:
        webbrowser.open(e["url"])
    except Exception as exc:
        return f"ERROR al abrir el navegador ({exc}). Enlace: {e['url']}"
    return f"Abierto '{titulo}' de {real}: {e['url']}"


def archivo_guardar(proyecto: str, ruta: str, nombre: str = "") -> str:
    """Copia un archivo del disco dentro de un proyecto de la torre.

    Args:
        proyecto: nombre del proyecto.
        ruta: ruta del archivo en el disco (p. ej. la de un adjunto de WhatsApp o del HUD).
        nombre: nombre con que guardarlo (vacío = el original).
    """
    origen = Path((ruta or "").strip().strip('"')).expanduser()
    if not origen.is_file():
        return f"ERROR: no existe el archivo {origen}."
    if origen.stat().st_size > MAX_ARCHIVO:
        return f"ERROR: {origen.name} pasa del máximo de {MAX_ARCHIVO // 1048576} MB."
    torre = get_torre()
    try:
        pid, real = torre.resolver(proyecto)
    except ValueError as exc:
        return f"ERROR: {exc}"
    nombre = (nombre or "").strip()
    if nombre and not Path(nombre).suffix:
        nombre += origen.suffix   # sin extensión no se sabría abrirlo
    try:
        a = torre.guardar_archivo(pid, nombre or origen.name, origen.read_bytes())
    except (OSError, ValueError) as exc:
        return f"ERROR al guardar el archivo: {exc}"
    mostrar()
    return f"Archivo guardado en '{real}':\n" + _fmt_archivo(a)


def archivo_borrar(proyecto: str, archivo: str) -> str:
    """Quita un archivo de un proyecto (borra la copia guardada).

    Args:
        proyecto: nombre del proyecto.
        archivo: nombre del archivo, o su número (#N de torre_ver).
    """
    torre = get_torre()
    try:
        pid, real = torre.resolver(proyecto)
    except ValueError as exc:
        return f"ERROR: {exc}"
    a = torre.buscar_archivo(pid, archivo)
    if a is None:
        return f"No hay ningún archivo '{archivo}' en '{real}'."
    torre.borrar_archivo(a["id"])
    return f"Archivo quitado de '{real}': {a['nombre']}"


def desactivar_modo_torre() -> str:
    """Cierra la pantalla de la torre de control y vuelve al HUD normal."""
    from cristopher import pantalla
    pantalla.desactivar("torre")
    return "Pantalla de la torre de control cerrada."
