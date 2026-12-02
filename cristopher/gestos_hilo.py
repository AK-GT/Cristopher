"""Hilo del modo gestos: cámara compartida -> reconocedor -> acciones del HUD.

Mientras `estado_gestos` esté activo toma un préstamo de la webcam (camara.py), voltea cada
frame (espejo), lo pasa al ReconocedorGestos y despacha los eventos a `acciones`, un dict
{tipo_de_evento: función sin argumentos} que pone quien arranca el hilo (hud/__main__.py):
los gestos solo llaman a lo que YA hacen los botones, y ninguno toca el gate §9.

Si algo falla (sin modelo, cámara ocupada, señal perdida) se apaga el modo y se dice por el bus:
nunca se queda "activado" sin reconocer nada.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

from cristopher import bus, camara, estado_gestos
from cristopher.config import DATA

MODELO = DATA / "gestos" / "modelos" / "hand_landmarker.task"
_PAUSA_S = 0.005           # solo para no saturar un núcleo; el ritmo real lo marca MediaPipe (~60 ms/frame)
_REINTENTO_S = 0.3         # sondeo del flag mientras el modo está apagado


# --- Vista de tu propia cámara en el HUD (para ver QUÉ está detectando) -------------
# Mismo patrón que la del Modo Seguro: stream MJPEG bajo demanda. Solo se dibuja y se
# codifica JPEG mientras haya algún suscriptor (recuadro visible), si no, coste cero.
_PREV_LOCK = threading.Lock()
_prev_subs = 0
_prev_jpg: bytes | None = None

_CONEXIONES = (
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
    (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18),
    (18, 19), (19, 20), (0, 17),
)
_VERDE, _ROJO, _GRIS, _AMBAR, _BLANCO = (80, 220, 100), (60, 60, 240), (150, 150, 150), (60, 210, 240), (245, 245, 245)


def preview_conectar() -> None:
    global _prev_subs
    with _PREV_LOCK:
        _prev_subs += 1


def preview_desconectar() -> None:
    global _prev_subs
    with _PREV_LOCK:
        _prev_subs = max(0, _prev_subs - 1)


def _hay_preview() -> bool:
    with _PREV_LOCK:
        return _prev_subs > 0


def obtener_preview_jpg() -> bytes | None:
    with _PREV_LOCK:
        return _prev_jpg


def _texto(img, s, org, color=_BLANCO, escala=0.5, grosor=1) -> None:
    import cv2
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, escala, (0, 0, 0), grosor + 2, cv2.LINE_AA)
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, escala, color, grosor, cv2.LINE_AA)


def _publicar_preview(frame, diag, ultimo: tuple[str, float] | None) -> None:
    """Dibuja sobre una COPIA del frame (ya en espejo): esqueleto de la mano, estado, postura
    vista, gesto candidato con su barra, motivo de descarte y el último evento disparado."""
    global _prev_jpg
    import cv2

    img = frame.copy()
    activo = diag.estado == "ACTIVO"
    if diag.mano and diag.puntos is not None:
        p = diag.puntos.astype(int)
        for a, b in _CONEXIONES:
            cv2.line(img, tuple(p[a]), tuple(p[b]), _VERDE if activo else _GRIS, 2, cv2.LINE_AA)
        for x, y in p:
            cv2.circle(img, (int(x), int(y)), 3, _BLANCO, -1)
    h, w = img.shape[:2]
    cv2.rectangle(img, (0, 0), (w, 30), (0, 0, 0), -1)
    _texto(img, "ESCUCHANDO" if activo else "EN ESPERA (palma quieta 1 s)", (8, 21),
           _VERDE if activo else _GRIS, 0.6, 2)
    cv2.rectangle(img, (0, h - 56), (w, h), (20, 20, 20), -1)
    _texto(img, f"vista: {diag.postura if diag.mano else 'sin mano'}", (8, h - 36))
    if diag.candidato:
        _texto(img, f"{diag.candidato}", (8, h - 14), _AMBAR)
        cv2.rectangle(img, (150, h - 24), (w - 10, h - 12), (70, 70, 70), -1)
        cv2.rectangle(img, (150, h - 24), (150 + int((w - 160) * min(1.0, diag.progreso)), h - 12), _VERDE, -1)
    elif diag.descarte:
        _texto(img, diag.descarte[:48], (8, h - 14), _ROJO, 0.45)
    if ultimo and time.monotonic() - ultimo[1] <= 1.2:
        (tw, th), _ = cv2.getTextSize(ultimo[0], cv2.FONT_HERSHEY_SIMPLEX, 1.1, 3)
        org = ((w - tw) // 2, (h + th) // 2)
        cv2.rectangle(img, (org[0] - 10, org[1] - th - 10), (org[0] + tw + 10, org[1] + 10), (0, 0, 0), -1)
        _texto(img, ultimo[0], org, _VERDE, 1.1, 3)
    if img.shape[1] > 400:        # la ventanita es pequeña: codificar menos píxeles quita carga al hilo
        img = cv2.resize(img, (400, int(img.shape[0] * 400 / img.shape[1])), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 65])
    if ok:
        with _PREV_LOCK:
            _prev_jpg = buf.tobytes()


class _PublicadorCursor:
    """Cursor virtual (Fase 3): publica la posición (<=25 Hz) y los clics por el bus.

    Solo muestra el cursor con el modo cursor encendido Y el reconocedor en ACTIVO (palma quieta
    hecha), igual que el resto de gestos: con las manos gesticulando al hablar no sale nada. Cada
    mensaje lleva `destino` ('proyector' si esa ventana está abierta, si no 'normal') porque el SSE
    llega a todas las ventanas del HUD y solo una debe ejecutar los clics."""

    def __init__(self, umbral_pinza: float) -> None:
        from cristopher.cursor_gestos import Cursor
        self._cursor = Cursor()
        self._umbral = umbral_pinza
        self._visible = False
        self._ult_pub = 0.0
        self._ult_xy: tuple[float, float] | None = None
        self._ult_mano = 0.0
        self._destino = ("normal", 0.0)

    def _destino_actual(self, ahora: float) -> str:
        if ahora - self._destino[1] > 2.0:      # esta_activo() escanea procesos: no a 25 Hz
            from cristopher import proyector
            self._destino = ("proyector" if proyector.esta_activo() else "normal", ahora)
        return self._destino[0]

    def _publicar(self, datos: dict, ahora: float) -> None:
        bus.cursor_gestos({**datos, "destino": self._destino_actual(ahora)})

    def frame(self, reconocedor, ancho: int, alto: int, ahora: float) -> None:
        rasgos = reconocedor.diag.rasgos
        activo = estado_gestos.cursor_activo() and reconocedor.estado == "ACTIVO"
        if activo and rasgos is not None:
            xy = self._cursor.actualizar(rasgos, ancho, alto, self._umbral,
                                         puno=reconocedor.diag.postura == "PUNO", ts=ahora)
            self._ult_mano = ahora
            movido = (self._ult_xy is None or xy is None
                      or abs(xy[0] - self._ult_xy[0]) + abs(xy[1] - self._ult_xy[1]) > 0.002)
            if xy is not None and ahora - self._ult_pub >= 0.04 and (movido or not self._visible):
                self._publicar({"x": xy[0], "y": xy[1], "visible": True}, ahora)
                self._visible, self._ult_pub, self._ult_xy = True, ahora, xy
        elif self._visible and (not activo or ahora - self._ult_mano > 0.3):
            self.ocultar(ahora)

    def clic(self, ahora: float) -> None:
        xy = self._cursor.posicion
        if xy is not None:
            self._publicar({"x": xy[0], "y": xy[1], "visible": True, "clic": True}, ahora)

    def ocultar(self, ahora: float) -> None:
        if self._visible:
            self._publicar({"visible": False}, ahora)
        self._visible, self._ult_xy = False, None
        self._cursor.reiniciar()


class _ControlPC:
    """Control del PC por gestos: la mano maneja el ratón y la rueda REALES (escritorio_gestos.py).

    Solo actúa con el reconocedor en ACTIVO (palma quieta hecha); si deja de estarlo, o la mano
    desaparece más de MANO_PERDIDA_S, SUELTA el botón. Gestos:
      - índice: mueve el cursor del sistema (zona de data/gestos/cursor.json -> pantalla principal);
      - pellizco (PINZA estable): al soltarlo antes de CLIC_MAX_S = clic en la posición donde estaba
        el cursor al empezar (congelado); si se mantiene, botón ABAJO (arrastrar) y el cursor sigue
        a la mano hasta soltar;
      - victoria (índice+corazón) + subir/bajar la mano = rueda, por posición, no por velocidad;
      - puño: TOQUE (suelto antes de 1 s, mínimo 0,2 s) = play/pausa al soltarlo; MANTENIDO 1 s =
        minimizar la ventana activa, una sola vez por puño. Se decide por la duración, no por el
        evento PUNO del reconocedor (que salta a los 200 ms y confundiría los dos casos). Un puño
        casual al relajar la mano es muy fácil: por eso minimizar exige mantenerlo y la ventanita
        enseña una barra que se llena;
      - tres dedos (índice, corazón y anular) y barrer la mano a un lado = siguiente / anterior
        pestaña (Ctrl+AvPág / Ctrl+RePág). Se mide el DESPLAZAMIENTO de la muñeca en una ventana de
        0,6 s, no la velocidad (el deslizar por velocidad falló en la práctica), y tras disparar el
        sentido contrario se ignora 1,2 s: es el brazo volviendo, no otro barrido."""

    CLIC_MAX_S = 0.6
    MANO_PERDIDA_S = 0.3
    SCROLL_POR_TAM = 9.0          # (6 x 1.5) clics de rueda por cada "tamaño de mano" que sube o baja la muñeca
    EPS_MOVER = 0.0004            # ~1 px en pantalla grande: no reenviar el mismo punto
    PUNO_TOQUE_MIN_S = 0.2        # menos que esto no es un gesto, es ruido
    PUNO_CERRAR_S = 1.0           # puño mantenido = minimizar la ventana activa
    TAB_DIST = 0.8                # barrido lateral que cambia de pestaña, en tamaños de mano (~8 cm)
    TAB_VENTANA_S = 0.6           # ... medido en este tiempo
    TAB_ENFRIAR_S = 0.35          # entre dos cambios
    TAB_RETORNO_S = 1.2           # tras cambiar, el sentido contrario no cuenta (es el brazo volviendo)

    def __init__(self, umbral_pinza: float) -> None:
        from cristopher.cursor_gestos import Cursor, leer_config
        cfg = leer_config()
        self._cursor = Cursor(cfg)
        self._signo_scroll = -1 if cfg.get("scroll_invertido") else 1
        self._umbral = umbral_pinza
        self._fase = "libre"                 # libre | pellizco | arrastre
        self._t_pinza = 0.0
        self._pos_pinza: tuple[float, float] | None = None
        self._ult_mano = 0.0
        self._ult_xy: tuple[float, float] | None = None
        self._scroll_y: float | None = None
        self._scroll_acum = 0.0
        self._puno_desde: float | None = None
        self._puno_cerrado = False
        self._tab_hist: deque[tuple[float, float]] = deque()    # (t, x de la muñeca en px)
        self._tab_ult_tres = 0.0
        self._tab_dir = 0
        self._tab_t = -9.0

    def frame(self, reconocedor, ancho: int, alto: int, ahora: float) -> None:
        from cristopher import escritorio_gestos as pc
        rasgos = reconocedor.diag.rasgos
        if reconocedor.estado != "ACTIVO" or rasgos is None:
            if self._fase != "libre" and (reconocedor.estado != "ACTIVO" or ahora - self._ult_mano > self.MANO_PERDIDA_S):
                self.soltar()
            self._scroll_y = None
            self._puno_desde = None               # mano perdida o modo en espera: ni toque ni cierre
            self._tab_hist.clear()
            return
        self._ult_mano = ahora
        postura = reconocedor.diag.postura       # suavizada por mayoría de votos
        self._puno(postura, reconocedor.diag, ahora, pc)

        if postura == "TRES_DEDOS":
            self._scroll_y = None
            self._pestana(rasgos, reconocedor.diag, ahora, pc)
            return                                # mientras se barre, el cursor no se mueve
        if self._tab_hist and ahora - self._tab_ult_tres > 0.25:
            self._tab_hist.clear()                # dejó los tres dedos (con un margen por parpadeo)

        if postura == "VICTORIA":
            self._rueda(rasgos, pc)
            return                                # mientras se hace scroll el cursor no se mueve
        self._scroll_y = None

        xy = self._cursor.actualizar(rasgos, ancho, alto, self._umbral,
                                     arrastrando=self._fase == "arrastre", puno=postura == "PUNO", ts=ahora)
        if self._fase != "pellizco" and xy is not None:
            if self._ult_xy is None or abs(xy[0] - self._ult_xy[0]) + abs(xy[1] - self._ult_xy[1]) > self.EPS_MOVER:
                pc.mover(*xy)
                self._ult_xy = xy

        if postura == "PINZA":
            if self._fase == "libre":
                self._fase, self._t_pinza, self._pos_pinza = "pellizco", ahora, self._cursor.posicion
            elif self._fase == "pellizco" and ahora - self._t_pinza >= self.CLIC_MAX_S:
                if self._pos_pinza is not None:
                    pc.mover(*self._pos_pinza)
                pc.boton("abajo")
                self._fase = "arrastre"
        elif self._fase == "pellizco":           # soltó pronto: clic donde estaba al empezar
            if self._pos_pinza is not None:
                pc.mover(*self._pos_pinza)
            pc.clic()
            self._fase = "libre"
        elif self._fase == "arrastre":
            pc.boton("arriba")
            self._fase = "libre"

    def _puno(self, postura: str, diag, ahora: float, pc) -> None:
        if postura == "PUNO":
            if self._puno_desde is None:
                self._puno_desde, self._puno_cerrado = ahora, False
            t = ahora - self._puno_desde
            if not self._puno_cerrado and t >= self.PUNO_CERRAR_S:
                pc.minimizar_ventana()
                self._puno_cerrado = True
            if self._puno_cerrado:
                diag.candidato, diag.progreso = "MINIMIZADO", 1.0
            elif t >= self.PUNO_TOQUE_MIN_S:
                diag.candidato, diag.progreso = "MINIMIZAR (1 s)", t / self.PUNO_CERRAR_S   # barra de la ventanita
        elif self._puno_desde is not None:
            t = ahora - self._puno_desde
            self._puno_desde = None
            if not self._puno_cerrado and t >= self.PUNO_TOQUE_MIN_S:
                pc.play_pausa()                    # fue un toque

    def _pestana(self, rasgos, diag, ahora: float, pc) -> None:
        self._tab_ult_tres = ahora
        x = rasgos.muneca[0]
        self._tab_hist.append((ahora, x))
        while self._tab_hist and ahora - self._tab_hist[0][0] > self.TAB_VENTANA_S:
            self._tab_hist.popleft()
        dx = (x - self._tab_hist[0][1]) / rasgos.tam      # >0: la mano fue hacia TU derecha (frame en espejo)

        def reiniciar() -> None:
            self._tab_hist.clear()
            self._tab_hist.append((ahora, x))

        if ahora - self._tab_t < self.TAB_ENFRIAR_S:
            reiniciar()
            return
        if ahora - self._tab_t < self.TAB_RETORNO_S and self._tab_dir and dx * self._tab_dir < 0:
            reiniciar()                                   # el brazo vuelve: no es otro barrido
            return
        if abs(dx) >= self.TAB_DIST:
            self._tab_dir = 1 if dx > 0 else -1
            self._tab_t = ahora
            reiniciar()
            pc.pestana(self._tab_dir)
        if ahora - self._tab_t < 1.0:
            diag.candidato = "PESTANA SIGUIENTE" if self._tab_dir > 0 else "PESTANA ANTERIOR"
            diag.progreso = 1.0
        else:
            diag.candidato, diag.progreso = "PESTANA (barrer)", min(1.0, abs(dx) / self.TAB_DIST)

    def _rueda(self, rasgos, pc) -> None:
        y = rasgos.muneca[1]
        if self._scroll_y is not None:
            # Mano hacia arriba (y decrece) = rueda hacia arriba. Se acumulan las fracciones.
            self._scroll_acum += (self._scroll_y - y) / rasgos.tam * self.SCROLL_POR_TAM * self._signo_scroll
            pasos = int(self._scroll_acum)
            if pasos:
                pc.scroll(pasos)
                self._scroll_acum -= pasos
        self._scroll_y = y

    def soltar(self) -> None:
        """Suelta el botón pase lo que pase (también con el kill-switch disparado)."""
        from cristopher import escritorio_gestos as pc
        pc.soltar_todo()
        self._fase = "libre"
        self._scroll_y, self._scroll_acum = None, 0.0


def _acciones_pc() -> dict[str, Callable[[], object]]:
    """Lo que hacen los gestos sueltos en el modo control del PC (reemplaza a las del HUD)."""
    from cristopher import escritorio_gestos as pc
    return {
        # El puño NO está aquí: lo gestiona _ControlPC por duración (toque = play/pausa, mantenido = minimizar).
        "PULGAR_ARRIBA": lambda: pc.volumen(+1),
        "PULGAR_ABAJO": lambda: pc.volumen(-1),
    }


def _despachar(ev, acciones: dict[str, Callable[[], object]]) -> None:
    bus.add_alerta(1, f"✋ gesto: {ev.tipo}")
    accion = acciones.get(ev.tipo)
    if accion is None:
        return
    try:
        accion()
    except Exception as exc:
        bus.log("error", f"gestos: falló la acción de {ev.tipo} ({exc})")


def _indice_camara() -> int:
    from cristopher import seguro
    return int(seguro._leer_config()["camara_indice"])   # la misma cámara que el Modo Seguro


def _sesion(acciones: dict[str, Callable[[], object]]) -> None:
    import cv2

    from cristopher.gestos import CFG, MANO_URL, ReconocedorGestos, descargar

    if not descargar(MANO_URL, MODELO, "hand_landmarker.task (~8 MB)"):
        raise RuntimeError("no se pudo descargar el modelo de la mano (hand_landmarker.task)")
    reconocedor = ReconocedorGestos(CFG, MODELO)
    cursor = _PublicadorCursor(CFG["pinza"])   # antes del try: el finally lo oculta siempre
    cam = camara.abrir(_indice_camara())
    try:
        if not cam.isOpened():
            raise RuntimeError("no se pudo abrir la webcam (¿otra app la tiene, Zoom/Teams/Meet?)")
        bus.set_gestos(True, False)
        bus.log("info", "gestos: reconociendo (palma abierta quieta 1 s para activar)")
        t0 = time.monotonic()
        escuchando = False
        ultimo: tuple[str, float] | None = None
        n = 0
        pc: _ControlPC | None = None
        acciones_pc = _acciones_pc()
        while estado_gestos.esta_activo():
            ok, frame = cam.read()
            if not ok:
                raise RuntimeError("se perdió la señal de la webcam")
            frame = cv2.flip(frame, 1)   # espejo ANTES de reconocer: derecha = tu derecha
            ahora_t = time.monotonic()
            en_cursor = estado_gestos.cursor_activo()
            en_pc = estado_gestos.pc_activo()
            reconocedor.palma_desactiva = not en_pc      # en el control del PC la palma abierta mueve el ratón
            if en_pc and pc is None:
                from cristopher import escritorio_gestos
                escritorio_gestos.iniciar()        # DPI, kill-switch listo y sin disparo anterior
                pc = _ControlPC(CFG["pinza"])
                bus.log("info", "gestos: control del PC ACTIVO (Ctrl+F3 lo corta todo)")
            elif not en_pc and pc is not None:
                pc.soltar()
                pc = None
            for ev in reconocedor.procesar(frame, int((ahora_t - t0) * 1000)):
                if en_pc and ev.tipo in ("APUNTAR_IZQ", "APUNTAR_DER", "PINZA"):
                    continue        # el índice mueve el ratón y el pellizco lo gestiona _ControlPC
                if en_cursor and ev.tipo in ("APUNTAR_IZQ", "APUNTAR_DER"):
                    continue        # con el cursor activo el índice lo mueve: no cambia de pantalla
                if en_cursor and ev.tipo == "PINZA":
                    ultimo = ("CLIC", ahora_t)
                    cursor.clic(ahora_t)
                    bus.add_alerta(1, "✋ gesto: CLIC")
                    continue
                ultimo = (ev.tipo, ahora_t)
                _despachar(ev, acciones_pc if en_pc else acciones)
            cursor.frame(reconocedor, frame.shape[1], frame.shape[0], ahora_t)
            if pc is not None:
                try:
                    from cristopher import escritorio_gestos
                    if escritorio_gestos.kill_switch_disparado():
                        raise escritorio_gestos.ControlDetenido("kill-switch")
                    pc.frame(reconocedor, frame.shape[1], frame.shape[0], ahora_t)
                except Exception as exc:
                    # Kill-switch (o cualquier fallo del ratón): se suelta todo y se apaga el modo
                    # entero. Nunca se queda "controlando" a medias.
                    from cristopher.control_total.driver import ControlDetenido
                    pc.soltar()
                    pc = None
                    estado_gestos.desactivar()
                    bus.set_gestos(False, False)
                    es_ks = isinstance(exc, ControlDetenido)
                    bus.log("warning" if es_ks else "error", f"gestos: control del PC detenido ({exc})")
                    bus.add_alerta(2, "Control del PC detenido (Ctrl+F3)" if es_ks else f"Control del PC detenido: {exc}")
            n += 1
            if n % 2 == 0 and _hay_preview():      # ~10 fps de vista; con el recuadro cerrado, nada
                _publicar_preview(frame, reconocedor.diag, ultimo)
            ahora = reconocedor.estado == "ACTIVO"
            if ahora != escuchando:
                escuchando = ahora
                bus.set_gestos(True, escuchando)
            time.sleep(_PAUSA_S)
    finally:
        if pc is not None:
            pc.soltar()               # nunca dejar un botón pulsado al salir
        cursor.ocultar(time.monotonic())
        global _prev_jpg
        with _PREV_LOCK:
            _prev_jpg = None          # un recuadro abierto después no debe mostrar un frame congelado
        cam.release()
        reconocedor.cerrar()


def hilo_gestos(acciones: dict[str, Callable[[], object]]) -> None:
    """Bucle del hilo daemon: duerme mientras el modo está apagado y no muere nunca."""
    while True:
        try:
            if not estado_gestos.esta_activo():
                time.sleep(_REINTENTO_S)
                continue
            _sesion(acciones)
            bus.set_gestos(False, False)    # apagado por el usuario: cámara ya liberada
        except Exception as exc:
            estado_gestos.desactivar()
            bus.set_gestos(False, False)
            bus.log("error", f"gestos: {exc}")
            bus.add_alerta(2, f"Gestos desactivados: {exc}")
            time.sleep(1)
