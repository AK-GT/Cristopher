/* CRISTOPHER HUD — Modo torre: Torre de Control de proyectos y sus conversaciones.

   Los datos vienen de GET /torre (data/memory.db vía torre.py). Cada tarjeta es un
   proyecto: estado, siguiente paso, botón "Continuar" a su conversación principal y el
   resto de enlaces. Los enlaces son <a target=_blank>: el HUD ya es un navegador, no
   hace falta backend para abrir. Lo que se edita aquí pasa por las MISMAS funciones
   que las tools (POST /torre/*), y lo que se guarda por voz llega por SSE
   (torre_cambio) sin recargar. Borrar un proyecto no se ofrece aquí: va por voz, con
   su confirmación. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

  const cuerpo = $("torre-cuerpo");
  if (!cuerpo) return;

  const ESTADOS = [["activo", "activo"], ["pausa", "en pausa"], ["bloqueado", "bloqueado"], ["terminado", "terminado"]];
  const ORDEN = { activo: 0, bloqueado: 1, pausa: 2, terminado: 3 };

  let proyectos = [];
  let filtro = "todos";
  let error = "";
  let seq = 0;

  function activo() { return document.body.dataset.modo === "torre"; }

  // ---------- Datos ----------
  function cargar() {
    const mio = ++seq;
    fetch("/torre").then((r) => r.json()).then((d) => {
      if (mio !== seq) return;
      proyectos = d.proyectos || [];
      error = d.ok ? "" : (d.error || "error al leer la torre");
      pintar();
    }).catch((e) => { error = String(e); pintar(); });
  }

  function post(ruta, cuerpoJson) {
    return fetch(ruta, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cuerpoJson),
    }).then((r) => r.json()).then((d) => {
      if (!d.ok) { error = d.texto || "no se pudo guardar"; pintar(); }
      return d;
    }).catch((e) => { error = String(e); pintar(); });
  }

  // ---------- Pintado ----------
  function pintarCuentas() {
    const enlaces = proyectos.reduce((n, p) => n + p.enlaces.length, 0);
    const activos = proyectos.filter((p) => p.estado === "activo").length;
    $("torre-cuentas").innerHTML = `<b>${activos}</b> activos · <b>${proyectos.length}</b> proyectos · <b>${enlaces}</b> enlaces`;
    $("torre-filtros").innerHTML = [["todos", "todos"], ...ESTADOS].map(([k, v]) =>
      `<button type="button" class="cal-btn${filtro === k ? " activo" : ""}" data-filtro="${k}">${v}</button>`).join("");
  }

  function tarjeta(p) {
    const principal = p.enlaces.find((e) => e.principal);
    const resto = p.enlaces.filter((e) => e !== principal);
    const opciones = ESTADOS.map(([k, v]) => `<option value="${k}"${p.estado === k ? " selected" : ""}>${v}</option>`).join("");
    const continuar = principal ? `
      <a class="torre-continuar" href="${esc(principal.url)}" target="_blank" rel="noopener">
        <span>Continuar: ${esc(principal.titulo || principal.url)}</span><small>${esc(principal.tipo)} ↗</small>
      </a>` : "";
    const lista = resto.map((e) => `
      <div class="torre-enlace" data-url="${esc(e.url)}">
        <span class="torre-tipo">${esc(e.tipo)}</span>
        <a href="${esc(e.url)}" target="_blank" rel="noopener" title="${esc(e.nota || e.url)}">${esc(e.titulo || e.url)}${e.nota ? " · " + esc(e.nota) : ""}</a>
        <button type="button" class="torre-icono" data-acc="principal" title="Marcar como principal">★</button>
        <button type="button" class="torre-icono" data-acc="quitar" title="Quitar enlace">✕</button>
      </div>`).join("");
    const sig = p.siguiente
      ? `<div class="torre-sig" data-acc="sig" title="Clic para editar"><small>siguiente paso</small>${esc(p.siguiente)}</div>`
      : `<div class="torre-sig vacio" data-acc="sig" title="Clic para editar">sin siguiente paso — clic para definirlo</div>`;
    return `
      <article class="torre-tarjeta ${esc(p.estado)}" data-nombre="${esc(p.nombre)}">
        <div class="torre-cab">
          <div class="torre-inicial" style="background:${esc(p.color || "#4B5568")}">${esc((p.nombre || "?").charAt(0).toUpperCase())}</div>
          <div class="torre-nombre">${esc(p.nombre)}</div>
          <select data-acc="estado" title="Estado">${opciones}</select>
        </div>
        ${sig}
        ${continuar}
        ${lista ? `<div class="torre-enlaces">${lista}</div>` : ""}
        ${!p.enlaces.length ? `<div class="torre-sig vacio">Sin conversaciones guardadas.</div>` : ""}
        <form class="torre-form-enlace" hidden autocomplete="off">
          <input name="url" type="url" placeholder="https://claude.ai/…" required />
          <input name="titulo" type="text" placeholder="Título (opcional)" maxlength="80" />
          <label><input name="principal" type="checkbox"${principal ? "" : " checked"} /> conversación principal</label>
          <button type="submit" class="cal-btn">guardar enlace</button>
        </form>
        <div class="torre-pie">
          <button type="button" class="cal-btn" data-acc="nuevo-enlace">+ enlace</button>
        </div>
      </article>`;
  }

  function pintar() {
    pintarCuentas();
    const visibles = proyectos
      .filter((p) => filtro === "todos" || p.estado === filtro)
      .sort((a, b) => (ORDEN[a.estado] ?? 9) - (ORDEN[b.estado] ?? 9) || String(b.actualizado).localeCompare(String(a.actualizado)));
    const err = error ? `<div class="torre-error">${esc(error)}</div>` : "";
    if (!proyectos.length) {
      cuerpo.innerHTML = `<i class="bracket"></i>${err}<div class="torre-vacio">Aún no hay proyectos. Crea uno arriba o pídeselo a CRISTOPHER.</div>`;
      return;
    }
    cuerpo.innerHTML = `<i class="bracket"></i>${err}` + (visibles.length
      ? `<div class="torre-grid">${visibles.map(tarjeta).join("")}</div>`
      : `<div class="torre-vacio">Ningún proyecto con ese estado.</div>`);
  }

  // ---------- Interacción ----------
  $("torre-filtros").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-filtro]");
    if (!b) return;
    filtro = b.dataset.filtro;
    pintar();
  });

  $("torre-nuevo").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const input = $("torre-nuevo-nombre");
    const nombre = input.value.trim();
    if (!nombre) return;
    input.value = "";
    error = "";
    post("/torre/proyecto", { nombre });
  });

  cuerpo.addEventListener("change", (ev) => {
    const sel = ev.target.closest("select[data-acc='estado']");
    if (!sel) return;
    const nombre = sel.closest(".torre-tarjeta").dataset.nombre;
    error = "";
    post("/torre/proyecto", { nombre, estado: sel.value });
  });

  cuerpo.addEventListener("click", (ev) => {
    const el = ev.target.closest("[data-acc]");
    if (!el || el.tagName === "SELECT") return;
    const card = el.closest(".torre-tarjeta");
    const nombre = card.dataset.nombre;
    const acc = el.dataset.acc;
    error = "";
    if (acc === "nuevo-enlace") {
      const f = card.querySelector(".torre-form-enlace");
      f.hidden = !f.hidden;
      if (!f.hidden) f.querySelector("input[name=url]").focus();
    } else if (acc === "principal" || acc === "quitar") {
      const url = el.closest(".torre-enlace").dataset.url;
      if (acc === "principal") post("/torre/enlace", { proyecto: nombre, url, principal: true });
      else post("/torre/enlace/borrar", { proyecto: nombre, url });
    } else if (acc === "sig") {
      editarSiguiente(el, nombre);
    }
  });

  // Siguiente paso: clic → input en su sitio; Enter guarda, Escape/blur cancela.
  function editarSiguiente(el, nombre) {
    if (el.querySelector("input")) return;
    const p = proyectos.find((x) => x.nombre === nombre);
    el.innerHTML = `<input type="text" maxlength="240" style="width:100%" value="${esc(p ? p.siguiente : "")}" />`;
    const input = el.querySelector("input");
    input.focus();
    input.addEventListener("keydown", (e) => {
      if (e.key === "Escape") pintar();
      if (e.key !== "Enter") return;
      e.preventDefault();
      const siguiente = input.value.trim();
      if (!siguiente) return pintar();
      post("/torre/proyecto", { nombre, siguiente });
    });
    input.addEventListener("blur", () => setTimeout(pintar, 150));
  }

  cuerpo.addEventListener("submit", (ev) => {
    const f = ev.target.closest(".torre-form-enlace");
    if (!f) return;
    ev.preventDefault();
    const nombre = f.closest(".torre-tarjeta").dataset.nombre;
    error = "";
    post("/torre/enlace", {
      proyecto: nombre,
      url: f.url.value.trim(),
      titulo: f.titulo.value.trim(),
      principal: f.principal.checked,
    });
  });

  const toggleBtn = $("torre-toggle");
  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      fetch("/modo_torre", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ activo: !activo() }),
      }).catch(() => {});
    });
  }

  // ---------- Chat espejo (mismo /enviar y mismo hilo, como en el calendario) ----------
  const chatLog = $("torre-chat-log");
  const PREFIJO = { user: "tú", answer: "CRIS", thought: "···", tool_call: "→", observation: "obs", error: "!!" };
  window.__hudTorreLog = function (e) {
    if (!chatLog) return;
    const d = document.createElement("div");
    d.className = "l " + e.kind;
    d.innerHTML = `<span class="t">${esc(e.hora || "")}</span><b>${esc(PREFIJO[e.kind] || e.kind)}</b> <span>${esc(e.text)}</span>`;
    chatLog.appendChild(d);
    while (chatLog.childElementCount > 80) chatLog.removeChild(chatLog.firstElementChild);
    chatLog.scrollTop = chatLog.scrollHeight;
  };
  $("torre-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const input = $("torre-entrada");
    const texto = input.value.trim();
    if (!texto) return;
    input.value = "";
    fetch("/enviar", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ texto }),
    }).catch(() => {});
  });

  // ---------- Ganchos que llama app.js (SSE) ----------
  window.__hudTorreSetModo = function (on) { if (on) cargar(); };
  window.__hudTorreCambio = function () { if (activo()) cargar(); };

  // El snapshot SSE puede haber llegado antes de que existieran los ganchos.
  if (activo()) cargar();
})();
