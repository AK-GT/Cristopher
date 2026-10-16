"""Herramientas de plantillas de horario (ver `plantillas_calendario.py`).

`plantilla_aplicar` crea en Google Calendar las ocurrencias de una plantilla en un
rango. Salta lo que ya pasó y lo que ya existe (mismo título a la misma hora), para
que aplicarla dos veces no duplique nada. Pasa por el gate de confirmación (§9) con
UNA sola pregunta para todo el lote, no una por evento.
"""

from __future__ import annotations

from datetime import date, timedelta

from cristopher import calendario, plantillas_calendario as plantillas
from cristopher.tools.google_tools import _confirm, _error_calendario, _mostrar_calendario

# Tope por aplicación: cada evento es una llamada a la API de Google.
MAX_EVENTOS = 200


def plantilla_guardar(nombre: str, bloques: list) -> str:
    """Crea o reemplaza una plantilla de horario fijo.

    Args:
        nombre: nombre corto ('insti', 'rutina finde').
        bloques: lista de {dias, inicio, fin, titulo, ubicacion}.
    """
    try:
        limpios = plantillas.guardar(nombre, bloques)
    except ValueError as exc:
        return f"ERROR: {exc}. No se guardó nada."
    return (f"Plantilla '{nombre.strip().lower()}' guardada ({len(limpios)} bloques):\n"
            + "\n".join(plantillas.fmt_bloque(b) for b in limpios))


def plantilla_listar() -> str:
    """Lista las plantillas de horario guardadas con sus bloques."""
    todas = plantillas.todas()
    if not todas:
        return "No hay plantillas de horario guardadas."
    return "\n".join(
        f"- {nombre}:\n" + "\n".join(plantillas.fmt_bloque(b) for b in bloques)
        for nombre, bloques in todas.items()
    )


def plantilla_borrar(nombre: str) -> str:
    """Borra una plantilla guardada (no toca eventos ya creados en el calendario)."""
    if plantillas.borrar(nombre):
        return f"Plantilla '{nombre}' borrada. Los eventos ya creados siguen en el calendario."
    return f"No existe ninguna plantilla llamada '{nombre}'."


def _fecha(s: str) -> date:
    try:
        return date.fromisoformat(s.strip()[:10])
    except ValueError:
        raise ValueError(f"fecha no válida '{s}' (se espera 'YYYY-MM-DD')")


def plantilla_aplicar(nombre: str, desde: str = "", hasta: str = "") -> str:
    """Crea en el calendario los eventos de una plantilla en un rango de fechas.

    Args:
        nombre: plantilla a aplicar.
        desde: primer día 'YYYY-MM-DD'. Vacío = hoy.
        hasta: último día 'YYYY-MM-DD' (inclusive). Vacío = 7 días desde 'desde'.
    """
    bloques = plantillas.obtener(nombre)
    if bloques is None:
        nombres = ", ".join(plantillas.todas()) or "ninguna"
        return f"ERROR: no existe la plantilla '{nombre}'. Guardadas: {nombres}."
    try:
        ini = _fecha(desde) if desde.strip() else date.today()
        fin = _fecha(hasta) if hasta.strip() else ini + timedelta(days=6)
        if fin < ini:
            raise ValueError("'hasta' debe ser igual o posterior a 'desde'")
        candidatas = [o for o in plantillas.ocurrencias(bloques, ini, fin)
                      if o["inicio"] > calendario.ahora()]
        existentes = calendario.eventos_rango(
            calendario.inicio_de_dia(ini), calendario.inicio_de_dia(fin + timedelta(days=1)),
            maximo=2500,
        )
    except Exception as exc:
        return _error_calendario(exc, "preparar la plantilla")

    ya = {(e["titulo"].casefold(), e["inicio"]) for e in existentes}
    nuevas = [o for o in candidatas if (o["titulo"].casefold(), o["inicio"]) not in ya]
    repetidas = len(candidatas) - len(nuevas)
    if not nuevas:
        return (f"Nada que crear: entre {ini:%d/%m} y {fin:%d/%m} la plantilla '{nombre}' "
                f"ya está puesta ({repetidas} ya existían) o cae en el pasado.")
    if len(nuevas) > MAX_EVENTOS:
        return (f"ERROR: serían {len(nuevas)} eventos (máximo {MAX_EVENTOS} por vez). "
                "Aplica la plantilla por tramos más cortos.")

    choques = []
    for o in nuevas:
        for e in existentes:
            if e["ocupa"] and e["inicio"] < o["fin"] and e["fin"] > o["inicio"]:
                choques.append(f"  {o['inicio']:%d/%m %H:%M} {o['titulo']} ⟷ {e['titulo']}")
    muestra = [calendario.fmt_evento({**o, "id": "nuevo", "todo_el_dia": False})
               .replace("- [id:nuevo] ", "- ") for o in nuevas[:15]]
    if len(nuevas) > 15:
        muestra.append(f"… y {len(nuevas) - 15} más.")
    preview = (f"Plantilla '{nombre}' del {ini:%d/%m} al {fin:%d/%m}: {len(nuevas)} eventos"
               + (f" ({repetidas} ya existían, se saltan)" if repetidas else "") + "\n"
               + "\n".join(muestra)
               + ("\n⚠ SE SOLAPAN:\n" + "\n".join(choques[:10]) if choques else ""))
    _mostrar_calendario(nuevas[0]["inicio"].date())
    if not _confirm(f"¿Aplicar esta plantilla al calendario?\n{preview}\n"):
        return "Aplicación CANCELADA por el usuario. No se creó nada."

    creados, fallos = 0, []
    for o in nuevas:
        try:
            calendario.crear(o["titulo"], o["inicio"], o["fin"], ubicacion=o["ubicacion"])
            creados += 1
        except Exception as exc:
            fallos.append(f"{o['inicio']:%d/%m %H:%M} {o['titulo']}: {exc}")
    resumen = f"Plantilla '{nombre}' aplicada: {creados} eventos creados"
    resumen += f", {repetidas} ya existían." if repetidas else "."
    if fallos:
        resumen += f"\nFALLARON {len(fallos)}:\n" + "\n".join(fallos[:10])
    return resumen
