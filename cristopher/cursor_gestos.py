"""Cursor virtual (Fase 3 y control del PC): el índice mueve un cursor.

Lógica pura, sin cámara y sin hilos (patrón de gestos.py): `Cursor.actualizar` convierte la punta
del índice (px de la cámara, ya en espejo) en una posición 0..1 de la pantalla. No hay homografía
de 4 esquinas: la webcam te mira a ti, no a la pantalla, así que basta una ZONA rectangular del
aire que se estira a toda la pantalla, como un trackpad.

Precisión (apuntar a cosas pequeñas): con la sensibilidad alta, 1 px de cámara son ~11 px de
pantalla y el temblor del modelo (1-2 px) se vuelve un cursor que tiembla 10-20 px. Dos medidas:
  - filtro One Euro (suaviza MUCHO con la mano casi quieta y casi nada al moverla rápido: ni
    temblor parado ni lag en movimiento) + una zona muerta de unos píxeles;
  - al empezar un pellizco, el cursor vuelve a donde estaba ~150 ms ANTES: la punta del índice
    se desplaza hacia el pulgar al cerrarlos y el clic caería fuera del objetivo.

La zona y los ajustes viven en data/gestos/cursor.json (editable a mano; se lee al arrancar la
sesión de gestos y, si falta o está corrupto, se usan los valores por defecto).
"""

from __future__ import annotations

import json
import math
import time
from collections import deque

from cristopher.config import DATA

_PATH = DATA / "gestos" / "cursor.json"
DEFECTO = {
    "zona": [0.2, 0.15, 0.8, 0.75],   # x0, y0, x1, y1 normalizados de la imagen de la cámara
    # Multiplica el recorrido: la zona se ENCOGE alrededor de su centro (2 = la mitad de zona, el
    # cursor recorre la pantalla con la mitad de movimiento). Más alto = más sensible pero menos
    # preciso. Subió de 1.0 a 1.5 y luego a 2.25 (1.5 x 1.5) a petición del usuario.
    "sensibilidad": 2.25,
    # Filtro tipo One Euro, en unidades de pantalla normalizada (0..1) y segundos. Valores elegidos
    # barriendo parámetros con temblor simulado (blanco, 1.5 px de cámara): temblor parado -27 %,
    # lag al moverse de ~94/27 px a ~11 px. Es un compromiso: más firme parado = más lag y al revés.
    "min_hz": 0.5,          # frecuencia de corte con la mano casi quieta: más bajo = más firme parado
    "beta": 24.0,           # cuánto sube el corte con la velocidad: más alto = menos lag al moverla
    "ventana_s": 0.5,       # ventana en la que se mide el desplazamiento neto (la velocidad)
    "zona_muerta": 0.0015,  # fracción de pantalla (~3 px): un movimiento menor se ignora
}
# Al acercarse a la pinza la punta del índice se desplaza hacia el pulgar: se congela el cursor
# antes de que los dedos se toquen, o el clic caería fuera del objetivo.
FACTOR_CONGELAR_PINZA = 1.5
REBOBINAR_S = 0.15       # al empezar a pellizcar, el cursor vuelve a donde estaba hace este tiempo
HISTORIAL_S = 0.5


def leer_config() -> dict:
    """Config con valores por defecto; crea el fichero la primera vez para que se pueda editar."""
    cfg = {**DEFECTO, "zona": list(DEFECTO["zona"])}
    try:
        crudo = json.loads(_PATH.read_text(encoding="utf-8"))
        zona = [float(v) for v in crudo.get("zona", [])]
        if len(zona) == 4 and zona[0] < zona[2] and zona[1] < zona[3]:
            cfg["zona"] = zona
        cfg["sensibilidad"] = min(5.0, max(0.3, float(crudo.get("sensibilidad", cfg["sensibilidad"]))))
        cfg["min_hz"] = min(10.0, max(0.05, float(crudo.get("min_hz", cfg["min_hz"]))))
        cfg["beta"] = min(50.0, max(0.0, float(crudo.get("beta", cfg["beta"]))))
        cfg["ventana_s"] = min(2.0, max(0.1, float(crudo.get("ventana_s", cfg["ventana_s"]))))
        cfg["zona_muerta"] = min(0.05, max(0.0, float(crudo.get("zona_muerta", cfg["zona_muerta"]))))
    except FileNotFoundError:
        try:
            _PATH.parent.mkdir(parents=True, exist_ok=True)
            _PATH.write_text(json.dumps(DEFECTO, indent=2), encoding="utf-8")
        except OSError:
            pass
    except (ValueError, TypeError, OSError):
        pass    # corrupto: se queda con el defecto
    return cfg


def _alfa(corte_hz: float, dt: float) -> float:
    tau = 1.0 / (2.0 * math.pi * corte_hz)
    return 1.0 / (1.0 + tau / dt)


class _OneEuro:
    """Filtro tipo One Euro (Casiez et al.): el corte sube con la velocidad, así que filtra mucho
    con la mano casi quieta y casi nada al moverla deprisa.

    Diferencia con el original: la velocidad se estima como el DESPLAZAMIENTO NETO en `ventana_s`
    (no frame a frame). Derivar frame a frame mezcla el temblor del modelo con el movimiento real y
    obligaba a elegir entre temblor y lag; el ruido aleatorio no se acumula en una ventana, el
    movimiento real sí."""

    def __init__(self, min_hz: float, beta: float, ventana_s: float = 0.25) -> None:
        self.min_hz, self.beta, self.ventana_s = min_hz, beta, ventana_s
        self._t = 0.0
        self.reset(None)

    def reset(self, x: float | None) -> None:
        self._x = x
        self._hist: deque[tuple[float, float]] = deque()
        if x is not None:
            self._hist.append((self._t, x))

    def __call__(self, x: float, dt: float) -> float:
        dt = max(dt, 1e-3)
        self._t += dt
        self._hist.append((self._t, x))
        if self._x is None:
            self._x = x
            return x
        # La muestra más antigua que aún no pasa de la ventana: de ahí sale la velocidad neta.
        while len(self._hist) > 2 and self._t - self._hist[1][0] >= self.ventana_s:
            self._hist.popleft()
        t0, x0 = self._hist[0]
        v = abs(x - x0) / (self._t - t0) if self._t - t0 > 1e-3 else 0.0
        self._x += _alfa(self.min_hz + self.beta * v, dt) * (x - self._x)
        return self._x


class Cursor:
    def __init__(self, cfg: dict | None = None) -> None:
        self.cfg = cfg or leer_config()
        self._xy: tuple[float, float] | None = None
        self._f: tuple[_OneEuro, _OneEuro] | None = None
        self._hist: deque[tuple[float, tuple[float, float]]] = deque()
        self._pinzando_prev = False
        self._congelado = False
        self._t_prev: float | None = None

    @property
    def posicion(self) -> tuple[float, float] | None:
        return self._xy

    def reiniciar(self) -> None:
        self._xy = self._f = self._t_prev = None
        self._hist.clear()
        self._pinzando_prev = self._congelado = False

    def _filtros(self) -> tuple[_OneEuro, _OneEuro]:
        c = self.cfg
        args = (c.get("min_hz", DEFECTO["min_hz"]), c.get("beta", DEFECTO["beta"]), c.get("ventana_s", DEFECTO["ventana_s"]))
        return _OneEuro(*args), _OneEuro(*args)

    def _rebobinar(self, ts: float) -> None:
        """Al empezar un pellizco: el cursor vuelve a donde estaba hace REBOBINAR_S (o a lo más
        antiguo que se recuerde), que es donde de verdad se estaba apuntando."""
        antiguo = None
        for t, xy in self._hist:
            if t > ts - REBOBINAR_S:
                break
            antiguo = xy
        if antiguo is None and self._hist:
            antiguo = self._hist[0][1]
        if antiguo is not None:
            self._xy = antiguo
            self._f = self._filtros()
            self._f[0].reset(antiguo[0])
            self._f[1].reset(antiguo[1])
            self._hist.clear()

    def actualizar(self, rasgos, ancho: int, alto: int, umbral_pinza: float,
                   arrastrando: bool = False, puno: bool = False,
                   ts: float | None = None) -> tuple[float, float] | None:
        """Nueva posición 0..1 del cursor, o la anterior si hay que congelarla. `rasgos` es el
        `Rasgos` de gestos.py: usa `indice` (px) y `dist_pinza`. `ts` en segundos (monótono).

        Se congela al acercarse a la pinza (el clic caería fuera) y con el PUÑO (cerrar la mano
        para el play/pausa no debe arrastrar el cursor). Antes también se congelaba cuando el
        índice no se medía como "extendido": al señalar hacia la pantalla, con el dedo apuntando a
        la cámara, esa medida falla y el cursor se quedaba pillado.

        `arrastrando` (botón del ratón pulsado, control del PC): la pinza NO congela, el cursor
        tiene que seguir la mano con los dedos juntos."""
        ts = time.monotonic() if ts is None else ts
        pinzando = rasgos.dist_pinza < FACTOR_CONGELAR_PINZA * umbral_pinza
        entra_pinza = pinzando and not self._pinzando_prev
        self._pinzando_prev = pinzando

        if not arrastrando and (pinzando or puno) and self._xy is not None:
            if entra_pinza and not puno:
                self._rebobinar(ts)
            self._congelado = True
            self._t_prev = ts
            return self._xy

        x0, y0, x1, y1 = self.cfg["zona"]
        s = self.cfg.get("sensibilidad", 1.0)
        # Se mide desde el centro de la zona y se amplifica: el centro sigue siendo el centro.
        nx = min(1.0, max(0.0, 0.5 + (rasgos.indice[0] / ancho - (x0 + x1) / 2) * s / (x1 - x0)))
        ny = min(1.0, max(0.0, 0.5 + (rasgos.indice[1] / alto - (y0 + y1) / 2) * s / (y1 - y0)))

        if self._f is None or self._congelado:      # tras un congelado el filtro arranca de cero
            self._f = self._filtros()
            self._congelado = False
        dt = 1 / 22 if self._t_prev is None else ts - self._t_prev
        self._t_prev = ts
        sx, sy = self._f[0](nx, dt), self._f[1](ny, dt)

        if self._xy is None:
            self._xy = (sx, sy)
        elif max(abs(sx - self._xy[0]), abs(sy - self._xy[1])) > self.cfg.get("zona_muerta", 0.0):
            self._xy = (sx, sy)
        self._hist.append((ts, self._xy))
        while self._hist and ts - self._hist[0][0] > HISTORIAL_S:
            self._hist.popleft()
        return self._xy
