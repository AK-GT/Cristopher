"""Plantillas de horario: bloques fijos que se repiten (el horario del insti, una
rutina) y que el usuario manda reproducir en el calendario cuando quiere, sin
rehacerlos cada semana.

Persisten en `data/plantillas_calendario.json` (gitignored, mismo patrón que
`briefing.json`): {nombre: [bloque, ...]}, con bloque =
{"dias": ["lun", ...], "inicio": "08:30", "fin": "14:30", "titulo": "...", "ubicacion": ""}.

Aquí solo vive la persistencia y el cálculo de ocurrencias (fechas reales en un rango).
Crear en Google lo hace `tools/plantillas_tools.py` sobre `calendario.py`. Se eligió
"plantilla que se aplica bajo demanda" frente a eventos recurrentes de Google: el
usuario decide en qué semanas va (vacaciones) y cada día puede tener bloques distintos.
"""

from __future__ import annotations

import json
import threading
from datetime import date, datetime, time, timedelta

from cristopher.config import DATA

_PATH = DATA / "plantillas_calendario.json"
_LOCK = threading.Lock()
DIAS = ("lun", "mar", "mie", "jue", "vie", "sab", "dom")
_ALIAS_DIA = {"mié": "mie", "miércoles": "mie", "miercoles": "mie", "sáb": "sab",
              "sábado": "sab", "sabado": "sab", "lunes": "lun", "martes": "mar",
              "jueves": "jue", "viernes": "vie", "domingo": "dom"}


def _leer() -> dict[str, list[dict]]:
    if not _PATH.exists():
        return {}
    try:
        data = json.loads(_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _escribir(data: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    _PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _dia(s: str) -> str:
    d = str(s).strip().lower()
    d = _ALIAS_DIA.get(d, d)[:3]
    if d not in DIAS:
        raise ValueError(f"día no válido '{s}' (usa lun, mar, mie, jue, vie, sab, dom)")
    return d


def _hora(s: str) -> time:
    try:
        return time.fromisoformat(str(s).strip().zfill(5))
    except ValueError:
        raise ValueError(f"hora no válida '{s}' (se espera 'HH:MM')")


def _normalizar_bloque(b: dict) -> dict:
    titulo = str(b.get("titulo", "")).strip()
    if not titulo:
        raise ValueError("cada bloque necesita un 'titulo'")
    dias = [_dia(d) for d in (b.get("dias") or [])]
    if not dias:
        raise ValueError(f"el bloque '{titulo}' no tiene días")
    ini, fin = _hora(b.get("inicio", "")), _hora(b.get("fin", ""))
    if fin <= ini:
        raise ValueError(f"en '{titulo}' el fin debe ser posterior al inicio")
    return {"dias": sorted(set(dias), key=DIAS.index), "inicio": ini.strftime("%H:%M"),
            "fin": fin.strftime("%H:%M"), "titulo": titulo,
            "ubicacion": str(b.get("ubicacion", "") or "").strip()}


def guardar(nombre: str, bloques: list[dict]) -> list[dict]:
    """Crea o REEMPLAZA la plantilla `nombre`. Lanza ValueError si algún bloque no
    es válido (no guarda nada a medias)."""
    nombre = (nombre or "").strip().lower()
    if not nombre:
        raise ValueError("la plantilla necesita un nombre")
    if not bloques:
        raise ValueError("la plantilla necesita al menos un bloque")
    limpios = [_normalizar_bloque(b) for b in bloques]
    with _LOCK:
        data = _leer()
        data[nombre] = limpios
        _escribir(data)
    return limpios


def borrar(nombre: str) -> bool:
    with _LOCK:
        data = _leer()
        if data.pop((nombre or "").strip().lower(), None) is None:
            return False
        _escribir(data)
    return True


def todas() -> dict[str, list[dict]]:
    return _leer()


def obtener(nombre: str) -> list[dict] | None:
    return _leer().get((nombre or "").strip().lower())


def fmt_bloque(b: dict) -> str:
    lugar = f" · {b['ubicacion']}" if b["ubicacion"] else ""
    return f"  {','.join(b['dias'])} {b['inicio']}–{b['fin']} · {b['titulo']}{lugar}"


def ocurrencias(bloques: list[dict], desde: date, hasta: date) -> list[dict]:
    """Bloques → eventos concretos con fecha en [desde, hasta] (ambos inclusive),
    ordenados. Hora local de ESA fecha (`astimezone()` sobre naive: horario de verano
    correcto, como `calendario.parse_dt`)."""
    out = []
    dia = desde
    while dia <= hasta:
        clave = DIAS[dia.weekday()]
        for b in bloques:
            if clave in b["dias"]:
                out.append({
                    "titulo": b["titulo"], "ubicacion": b["ubicacion"],
                    "inicio": datetime.combine(dia, _hora(b["inicio"])).astimezone(),
                    "fin": datetime.combine(dia, _hora(b["fin"])).astimezone(),
                })
        dia += timedelta(days=1)
    return sorted(out, key=lambda o: o["inicio"])
