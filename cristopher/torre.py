"""Torre de Control: proyectos del usuario y los enlaces a sus conversaciones de Claude.

Persistida en el SQLite EXISTENTE (data/memory.db, como tareas.py/notas.py) con dos
tablas propias: `torre_proyectos` (estado + siguiente paso) y `torre_enlaces` (chats,
sesiones, repos…). Un enlace `principal` por proyecto: el que abre "continúa con X".
El tipo de enlace NO se guarda: se deduce de la URL al mostrarlo (`tipo_enlace`).

Archivos: tabla `torre_archivos` + una COPIA física en data/torre/<id proyecto>/, para
que sobrevivan aunque se mueva el original (y porque desde el HUD o WhatsApp no hay
ruta local que referenciar). En la tabla se guarda la ruta RELATIVA a esa carpeta; el
HUD sirve los archivos por id, nunca por ruta.

Los nombres se resuelven sin mayúsculas ni acentos, exacto y luego "contiene". Esto
resuelve un ARGUMENTO que ya eligió el modelo, no enruta por keywords.
"""

from __future__ import annotations

import mimetypes
import re
import shutil
import sqlite3
import threading
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from cristopher.config import DATA

ESTADOS = ("activo", "pausa", "bloqueado", "terminado")
# Misma paleta que el prototipo de claude.ai, para que los colores importados encajen.
COLORES = ("#2F55E4", "#D2543A", "#1F8A55", "#B0379A", "#C98A00", "#0E8CA8", "#6B49D6", "#4B5568")
ARCHIVOS_DIR = DATA / "torre"
MAX_ARCHIVO = 25 * 1024 * 1024   # 25 MB: la subida del HUD viaja en base64 dentro de un JSON


# Callback de "algo cambió" (lo engancha el HUD a bus.torre_cambio, igual que
# calendario.set_on_cambio): así lo guardado por voz aparece en pantalla sin recargar.
# torre.py no importa el bus para no atarse al HUD.
_on_cambio = None


def set_on_cambio(cb) -> None:
    global _on_cambio
    _on_cambio = cb


def _avisar() -> None:
    if _on_cambio is not None:
        try:
            _on_cambio()
        except Exception:
            pass


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _norm(s: str) -> str:
    """Minúsculas y sin acentos: 'Basketbáll ' -> 'basketball'."""
    s = unicodedata.normalize("NFKD", (s or "").strip().lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def tipo_enlace(url: str) -> str:
    """chat / sesión / proyecto / artifact / claude / repo / web, deducido de la URL."""
    try:
        u = urlparse(url)
    except ValueError:
        return "web"
    host = (u.hostname or "").removeprefix("www.")
    path = u.path or ""
    if host.endswith("claude.ai"):
        if path.startswith("/code"):
            return "sesión"
        if path.startswith("/chat"):
            return "chat"
        if path.startswith("/project"):
            return "proyecto"
        if "artifact" in path:
            return "artifact"
        return "claude"
    if host == "github.com":
        return "repo"
    return "web"


def _nombre_seguro(nombre: str) -> str:
    """Nombre de archivo válido en Windows: sin ruta ni caracteres prohibidos."""
    nombre = Path((nombre or "").replace("\\", "/")).name
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nombre).strip(" .")
    return nombre[:120] or "archivo"


class Torre:
    """Proyectos y enlaces en data/memory.db (tablas `torre_proyectos`/`torre_enlaces`)."""

    def __init__(self, db_path: Optional[str] = None) -> None:
        DATA.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            db_path or str(DATA / "memory.db"), check_same_thread=False, timeout=5
        )
        self._lock = threading.Lock()
        with self._conn:
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS torre_proyectos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre TEXT NOT NULL UNIQUE,
                    estado TEXT NOT NULL DEFAULT 'activo',
                    siguiente TEXT NOT NULL DEFAULT '',
                    color TEXT NOT NULL DEFAULT '',
                    creado TEXT NOT NULL,
                    actualizado TEXT NOT NULL
                )"""
            )
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS torre_enlaces (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    proyecto_id INTEGER NOT NULL,
                    url TEXT NOT NULL,
                    titulo TEXT NOT NULL DEFAULT '',
                    nota TEXT NOT NULL DEFAULT '',
                    principal INTEGER NOT NULL DEFAULT 0,
                    creado TEXT NOT NULL
                )"""
            )
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS torre_archivos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    proyecto_id INTEGER NOT NULL,
                    nombre TEXT NOT NULL,
                    ruta TEXT NOT NULL,
                    mime TEXT NOT NULL DEFAULT '',
                    bytes INTEGER NOT NULL DEFAULT 0,
                    creado TEXT NOT NULL
                )"""
            )

    # --- Proyectos ------------------------------------------------------------
    def _resolver(self, nombre: str) -> tuple[int, str]:
        """(id, nombre) del proyecto que encaja. Llamar con el lock cogido."""
        rows = self._conn.execute("SELECT id, nombre FROM torre_proyectos").fetchall()
        buscado = _norm(nombre)
        if not buscado:
            raise ValueError("No se indicó ningún proyecto.")
        exactos = [r for r in rows if _norm(r[1]) == buscado]
        if exactos:
            return exactos[0]
        parciales = [r for r in rows if buscado in _norm(r[1]) or _norm(r[1]) in buscado]
        if len(parciales) == 1:
            return parciales[0]
        nombres = ", ".join(r[1] for r in (parciales or rows)) or "(ninguno)"
        if parciales:
            raise ValueError(f"'{nombre}' encaja con varios proyectos: {nombres}. ¿Cuál?")
        raise ValueError(f"No hay ningún proyecto '{nombre}'. Proyectos: {nombres}.")

    def resolver(self, nombre: str) -> tuple[int, str]:
        with self._lock:
            return self._resolver(nombre)

    def guardar_proyecto(
        self, nombre: str, estado: str = "", siguiente: str = "", color: str = ""
    ) -> tuple[bool, str]:
        """Crea o actualiza (por nombre exacto normalizado). Solo pisa los campos que
        vengan no vacíos. Devuelve (creado, nombre)."""
        nombre = (nombre or "").strip()
        with self._lock, self._conn:
            ahora = _now()
            fila = next(
                (r for r in self._conn.execute("SELECT id, nombre FROM torre_proyectos")
                 if _norm(r[1]) == _norm(nombre)),
                None,
            )
            if fila is None:
                n = self._conn.execute("SELECT COUNT(*) FROM torre_proyectos").fetchone()[0]
                self._conn.execute(
                    "INSERT INTO torre_proyectos (nombre, estado, siguiente, color, creado, actualizado) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (nombre, estado or "activo", siguiente, color or COLORES[n % len(COLORES)],
                     ahora, ahora),
                )
                resultado = True, nombre
            else:
                pid, nombre_real = fila
                if estado:
                    self._conn.execute("UPDATE torre_proyectos SET estado=? WHERE id=?", (estado, pid))
                if siguiente:
                    self._conn.execute("UPDATE torre_proyectos SET siguiente=? WHERE id=?", (siguiente, pid))
                if color:
                    self._conn.execute("UPDATE torre_proyectos SET color=? WHERE id=?", (color, pid))
                self._conn.execute("UPDATE torre_proyectos SET actualizado=? WHERE id=?", (ahora, pid))
                resultado = False, nombre_real
        _avisar()
        return resultado

    def borrar_proyecto(self, proyecto_id: int) -> None:
        """Borra el proyecto, sus enlaces, sus archivos y la carpeta con las copias."""
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM torre_enlaces WHERE proyecto_id=?", (proyecto_id,))
            self._conn.execute("DELETE FROM torre_archivos WHERE proyecto_id=?", (proyecto_id,))
            self._conn.execute("DELETE FROM torre_proyectos WHERE id=?", (proyecto_id,))
        shutil.rmtree(ARCHIVOS_DIR / str(proyecto_id), ignore_errors=True)
        _avisar()

    def listar(self) -> list[dict]:
        """Todos los proyectos con su nº de enlaces/archivos y si tienen principal."""
        with self._lock:
            rows = self._conn.execute(
                """SELECT p.id, p.nombre, p.estado, p.siguiente, p.color, p.creado, p.actualizado,
                          (SELECT COUNT(*) FROM torre_enlaces e WHERE e.proyecto_id = p.id),
                          (SELECT COALESCE(MAX(principal), 0) FROM torre_enlaces e WHERE e.proyecto_id = p.id),
                          (SELECT COUNT(*) FROM torre_archivos a WHERE a.proyecto_id = p.id)
                   FROM torre_proyectos p ORDER BY p.actualizado DESC"""
            ).fetchall()
        claves = ("id", "nombre", "estado", "siguiente", "color", "creado", "actualizado",
                  "n_enlaces", "con_principal", "n_archivos")
        return [dict(zip(claves, r)) for r in rows]

    def enlaces(self, proyecto_id: int) -> list[dict]:
        """Enlaces del proyecto: principal primero, luego el más reciente."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, url, titulo, nota, principal, creado FROM torre_enlaces "
                "WHERE proyecto_id=? ORDER BY principal DESC, id DESC",
                (proyecto_id,),
            ).fetchall()
        claves = ("id", "url", "titulo", "nota", "principal", "creado")
        return [dict(zip(claves, r)) for r in rows]

    def proyecto(self, proyecto_id: int) -> Optional[dict]:
        return next((p for p in self.listar() if p["id"] == proyecto_id), None)

    # --- Enlaces --------------------------------------------------------------
    def guardar_enlace(
        self, proyecto_id: int, url: str, titulo: str = "", nota: str = "", principal: bool = False
    ) -> bool:
        """Añade el enlace (o lo actualiza si esa URL ya está en el proyecto). Si es
        principal, desmarca los demás. Devuelve True si era nuevo."""
        with self._lock, self._conn:
            if principal:
                self._conn.execute(
                    "UPDATE torre_enlaces SET principal=0 WHERE proyecto_id=?", (proyecto_id,)
                )
            fila = self._conn.execute(
                "SELECT id FROM torre_enlaces WHERE proyecto_id=? AND url=?", (proyecto_id, url)
            ).fetchone()
            if fila:
                eid = fila[0]
                if titulo:
                    self._conn.execute("UPDATE torre_enlaces SET titulo=? WHERE id=?", (titulo, eid))
                if nota:
                    self._conn.execute("UPDATE torre_enlaces SET nota=? WHERE id=?", (nota, eid))
                if principal:
                    self._conn.execute("UPDATE torre_enlaces SET principal=1 WHERE id=?", (eid,))
            else:
                self._conn.execute(
                    "INSERT INTO torre_enlaces (proyecto_id, url, titulo, nota, principal, creado) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (proyecto_id, url, titulo, nota, int(principal), _now()),
                )
            self._conn.execute(
                "UPDATE torre_proyectos SET actualizado=? WHERE id=?", (_now(), proyecto_id)
            )
        _avisar()
        return fila is None

    def _buscar_enlace(self, proyecto_id: int, texto: str) -> Optional[dict]:
        """El enlace cuya URL sea `texto`, o cuyo título/nota lo contenga (sin acentos).
        Con `texto` vacío: el principal, o el más reciente si no hay principal."""
        enlaces = self.enlaces(proyecto_id)
        if not enlaces:
            return None
        if not (texto or "").strip():
            return enlaces[0]
        buscado = _norm(texto)
        for e in enlaces:
            if e["url"] == texto.strip():
                return e
        for e in enlaces:
            if buscado in _norm(e["titulo"]) or buscado in _norm(e["nota"]):
                return e
        return None

    def enlace_para_abrir(self, proyecto_id: int, conversacion: str = "") -> Optional[dict]:
        return self._buscar_enlace(proyecto_id, conversacion)

    def borrar_enlace(self, proyecto_id: int, url_o_titulo: str) -> Optional[dict]:
        if not (url_o_titulo or "").strip():
            return None
        e = self._buscar_enlace(proyecto_id, url_o_titulo)
        if e is None:
            return None
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM torre_enlaces WHERE id=?", (e["id"],))
        _avisar()
        return e

    # --- Archivos -------------------------------------------------------------
    @staticmethod
    def _fila_archivo(r) -> dict:
        d = dict(zip(("id", "proyecto_id", "nombre", "ruta", "mime", "bytes", "creado"), r))
        d["ruta_absoluta"] = str(ARCHIVOS_DIR / d["ruta"])
        return d

    def archivos(self, proyecto_id: int) -> list[dict]:
        """Archivos del proyecto, el más reciente primero."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, proyecto_id, nombre, ruta, mime, bytes, creado FROM torre_archivos "
                "WHERE proyecto_id=? ORDER BY id DESC",
                (proyecto_id,),
            ).fetchall()
        return [self._fila_archivo(r) for r in rows]

    def archivo(self, archivo_id: int) -> Optional[dict]:
        with self._lock:
            r = self._conn.execute(
                "SELECT id, proyecto_id, nombre, ruta, mime, bytes, creado FROM torre_archivos WHERE id=?",
                (archivo_id,),
            ).fetchone()
        return self._fila_archivo(r) if r else None

    def guardar_archivo(self, proyecto_id: int, nombre: str, datos: bytes, mime: str = "") -> dict:
        """Copia `datos` a data/torre/<proyecto>/ y lo registra. Si el nombre ya existe
        en el proyecto, añade ' (2)', ' (3)'…; nunca pisa una copia anterior."""
        if not datos:
            raise ValueError("el archivo está vacío")
        if len(datos) > MAX_ARCHIVO:
            raise ValueError(
                f"el archivo pesa {len(datos) // 1048576} MB; el máximo son {MAX_ARCHIVO // 1048576} MB"
            )
        nombre = _nombre_seguro(nombre)
        carpeta = ARCHIVOS_DIR / str(proyecto_id)
        with self._lock, self._conn:
            carpeta.mkdir(parents=True, exist_ok=True)
            base, ext = Path(nombre).stem, Path(nombre).suffix
            destino, n = carpeta / nombre, 2
            while destino.exists():
                destino = carpeta / f"{base} ({n}){ext}"
                n += 1
            destino.write_bytes(datos)
            mime = mime or mimetypes.guess_type(destino.name)[0] or "application/octet-stream"
            cur = self._conn.execute(
                "INSERT INTO torre_archivos (proyecto_id, nombre, ruta, mime, bytes, creado) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (proyecto_id, destino.name, f"{proyecto_id}/{destino.name}", mime, len(datos), _now()),
            )
            self._conn.execute(
                "UPDATE torre_proyectos SET actualizado=? WHERE id=?", (_now(), proyecto_id)
            )
            aid = cur.lastrowid
        _avisar()
        return self.archivo(aid)

    def buscar_archivo(self, proyecto_id: int, texto: str) -> Optional[dict]:
        """Por id ('#3' o '3') o por nombre (sin acentos, exacto y luego "contiene")."""
        archivos = self.archivos(proyecto_id)
        t = (texto or "").strip().lstrip("#")
        if t.isdigit():
            return next((a for a in archivos if a["id"] == int(t)), None)
        buscado = _norm(t)
        if not buscado:
            return None
        return (next((a for a in archivos if _norm(a["nombre"]) == buscado), None)
                or next((a for a in archivos if buscado in _norm(a["nombre"])), None))

    def borrar_archivo(self, archivo_id: int) -> Optional[dict]:
        a = self.archivo(archivo_id)
        if a is None:
            return None
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM torre_archivos WHERE id=?", (archivo_id,))
        Path(a["ruta_absoluta"]).unlink(missing_ok=True)
        _avisar()
        return a


# --- Singleton perezoso -------------------------------------------------------
_TORRE: Optional[Torre] = None
_TORRE_LOCK = threading.Lock()


def get_torre() -> Torre:
    global _TORRE
    if _TORRE is None:
        with _TORRE_LOCK:
            if _TORRE is None:
                _TORRE = Torre()
    return _TORRE
