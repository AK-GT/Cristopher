/* CRISTOPHER HUD — cursor virtual de los gestos (Fase 3).
 *
 * El backend (gestos_hilo.py) manda la posición normalizada 0..1 del índice y los clics de la
 * pinza por SSE ("cursor"). Esto los pinta y los convierte en eventos del DOM. NO mueve el ratón
 * del sistema: solo actúa dentro de esta página.
 *
 * Tres reglas de seguridad que viven AQUÍ, en código, no en ningún prompt:
 *  - un gesto nunca toca el gate §9: los clics sobre una confirmación pendiente se ignoran;
 *  - tampoco mueve el modo automático (⚡), que solo mueve el usuario con el ratón;
 *  - el SSE llega a TODAS las ventanas del HUD (normal y proyector): cada mensaje lleva `destino`
 *    y solo la ventana destinataria pinta y ejecuta, o cada clic se ejecutaría dos veces.
 */
(function () {
  "use strict";

  const el = document.getElementById("cursor-gestos");
  if (!el) return;

  const EXCLUIDOS = ".confirm-overlay, .confirm-overlay *, #btn-auto";
  // El navegador exige un gesto real del usuario para abrir selectores de archivo o pestañas.
  const NO_SINTETICO = "input[type=file], a[href^='http']";
  const CLICABLE = "button, a, [role=button], summary, select, input, textarea, .redes-tarjeta, .item, .torre-proyecto";

  let previo = null;     // elemento sobre el que estaba el cursor (para pointerout)

  const soyProyector = () => document.body.dataset.proyector === "1";

  function puntero(tipo, objetivo, relacionado, x, y) {
    try {
      objetivo.dispatchEvent(new PointerEvent(tipo, {
        bubbles: true, cancelable: true, clientX: x, clientY: y, view: window,
        pointerType: "mouse", pointerId: 1, isPrimary: true, relatedTarget: relacionado || null,
      }));
    } catch (_) { /* un objetivo raro no debe romper el cursor */ }
  }

  function pulso(clase) {
    el.classList.remove("clic", "bloqueado");
    void el.offsetWidth;                    // reinicia la animación aunque se repita
    el.classList.add(clase);
  }

  function ocultar() {
    el.hidden = true;
    if (previo) { puntero("pointerout", previo, null, 0, 0); previo = null; }
  }

  function mover(x, y) {
    const cx = x * window.innerWidth, cy = y * window.innerHeight;
    el.hidden = false;
    el.style.left = cx + "px";
    el.style.top = cy + "px";
    // pointer-events:none en el cursor: elementFromPoint ve lo que hay DEBAJO.
    const t = document.elementFromPoint(cx, cy);
    el.classList.toggle("clicable", !!(t && t.closest(CLICABLE) && !t.closest(EXCLUIDOS)));
    if (t !== previo) {
      // El hover de redes.js escucha pointerover/pointerout; el :hover de CSS no se activa solo.
      if (previo) puntero("pointerout", previo, t, cx, cy);
      if (t) puntero("pointerover", t, previo, cx, cy);
      previo = t;
    }
    // El fondo (bg.js) reacciona al ratón: se le da el mismo movimiento.
    window.dispatchEvent(new MouseEvent("mousemove", { clientX: cx, clientY: cy }));
    return [cx, cy, t];
  }

  function clic(cx, cy, t) {
    if (!t) return;
    if (t.closest(EXCLUIDOS) || t.closest(NO_SINTETICO)) { pulso("bloqueado"); return; }
    // Con coordenadas: la barra del reproductor y el calendario leen clientX/clientY.
    t.dispatchEvent(new MouseEvent("click", {
      bubbles: true, cancelable: true, clientX: cx, clientY: cy, view: window,
    }));
    pulso("clic");
  }

  window.__hudCursor = function (d) {
    if (!d || (d.destino === "proyector") !== soyProyector()) {
      if (!el.hidden) ocultar();             // otra ventana es la destinataria
      return;
    }
    if (!d.visible) { ocultar(); return; }
    const r = mover(d.x, d.y);
    if (d.clic) clic(r[0], r[1], r[2]);
  };
})();
