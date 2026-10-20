/* CRISTOPHER HUD — Modo torre: Torre de Control de proyectos y sus conversaciones.

   Los datos vienen de GET /torre (data/memory.db vía torre.py). Cada tarjeta es un
   proyecto: estado, siguiente paso, botón "Continuar" a su conversación principal, el
   resto de enlaces y sus archivos (la primera imagen hace de portada). ⤢ o clic en el
   nombre abre la VISTA AMPLIADA con todo: fechas, enlaces con nota, galería de
   imágenes y lista de archivos. Enlaces y archivos son <a target=_blank>: el HUD ya es
   un navegador (PDF e imágenes se ven en él; GET /torre/archivo?id=N, nunca por ruta).

   Lo que se edita aquí pasa por las MISMAS funciones que las tools (POST /torre/*), y
   lo que se guarda por voz llega por SSE (torre_cambio) sin recargar. Los archivos se
   suben arrastrándolos a una tarjeta o con "+ archivo" (base64 en JSON, como los
   adjuntos del chat). Borrar un proyecto no se ofrece aquí: va por voz, con su
   confirmación. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

  const cuerpo = $("torre-cuerpo");
  if (!cuerpo) return;

  const ESTADOS = [["activo", "activo"], ["pausa", "en pausa"], ["bloqueado", "bloqueado"], ["terminado", "terminado"]];
  const ORDEN = { activo: 0, bloqueado: 1, pausa: 2, terminado: 3 };
  const MAX_BYTES = 25 * 1024 * 1024;   // mismo tope que torre.py::MAX_ARCHIVO

  let proyectos = [];
  let filtro = "todos";
  let error = "";
  let aviso = "";
  let expandido = null;   // id del proyecto abierto en la vista ampliada
  let seq = 0;

  function activo() { return document.body.dataset.modo === "torre"; }
  const urlArchivo = (a) => `/torre/archivo?id=${a.id}`;
  const esImagen = (a) => (a.mime || "").startsWith("image/");
  function tamano(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; }
  function fecha(s) { return (s || "").replace("T", " ").slice(0, 16); }
  function extension(a) { const m = /\.([^.]+)$/.exec(a.nombre || ""); return m ? m[1] : "archivo"; }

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

  function subir(nombreProyecto, files) {
    for (const f of files) {
      if (f.size > MAX_BYTES) { error = `${f.name} pasa del máximo de 25 MB.`; pintar(); continue; }
      aviso = `subiendo ${f.name}…`; pintar();
      const lector = new FileReader();
      lector.onload = () => {
        const b64 = String(lector.result).split(",")[1] || "";
        post("/torre/archivo", { proyecto: nombreProyecto, nombre: f.name, mime: f.type, datos_b64: b64 })
          .then(() => { aviso = ""; pintar(); });
      };
      lector.readAsDataURL(f);
    }
  }

  // ---------- Pintado ----------
  function pintarCuentas() {
    const enlaces = proyectos.reduce((n, p) => n + p.enlaces.length, 0);
    const archivos = proyectos.reduce((n, p) => n + p.archivos.length, 0);
    const activos = proyectos.filter((p) => p.estado === "activo").length;
    $("torre-cuentas").innerHTML = `<b>${activos}</b> activos · <b>${proyectos.length}</b> proyectos · <b>${enlaces}</b> enlaces · <b>${archivos}</b> archivos`;
    $("torre-filtros").innerHTML = [["todos", "todos"], ...ESTADOS].map(([k, v]) =>
      `<button type="button" class="cal-btn${filtro === k ? " activo" : ""}" data-filtro="${k}">${v}</button>`).join("");
  }

  function selectEstado(p) {
    const opciones = ESTADOS.map(([k, v]) => `<option value="${k}"${p.estado === k ? " selected" : ""}>${v}</option>`).join("");
    return `<select data-acc="estado" title="Estado">${opciones}</select>`;
  }
  function bloqueSiguiente(p) {
    return p.siguiente
      ? `<div class="torre-sig" data-acc="sig" title="Clic para editar"><small>siguiente paso</small>${esc(p.siguiente)}</div>`
      : `<div class="torre-sig vacio" data-acc="sig" title="Clic para editar">sin siguiente paso — clic para definirlo</div>`;
  }
  function botonContinuar(p) {
    const e = p.enlaces.find((x) => x.principal);
    return e ? `
      <a class="torre-continuar" href="${esc(e.url)}" target="_blank" rel="noopener">
        <span>Continuar: ${esc(e.titulo || e.url)}</span><small>${esc(e.tipo)} ↗</small>
      </a>` : "";
  }
  function filaEnlace(e, conFecha) {
    return `
      <div class="torre-enlace" data-url="${esc(e.url)}">
        <span class="torre-tipo">${e.principal ? "★ " : ""}${esc(e.tipo)}</span>
        <a href="${esc(e.url)}" target="_blank" rel="noopener" title="${esc(e.nota || e.url)}">${esc(e.titulo || e.url)}${e.nota ? " · " + esc(e.nota) : ""}</a>
        ${conFecha ? `<span class="torre-fecha">${esc(fecha(e.creado))}</span>` : ""}
        ${e.principal ? "" : `<button type="button" class="torre-icono" data-acc="principal" title="Marcar como principal">★</button>`}
        <button type="button" class="torre-icono" data-acc="quitar" title="Quitar enlace">✕</button>
      </div>`;
  }
  function filaArchivo(a, conFecha) {
    return `
      <div class="torre-enlace" data-archivo="${a.id}">
        <span class="torre-tipo">${esc(extension(a))}</span>
        <a href="${urlArchivo(a)}" target="_blank" rel="noopener" title="${esc(a.nombre)}">${esc(a.nombre)}</a>
        <span class="torre-fecha">${tamano(a.bytes)}${conFecha ? " · " + esc(fecha(a.creado)) : ""}</span>
        <button type="button" class="torre-icono" data-acc="quitar-archivo" title="Quitar archivo">✕</button>
      </div>`;
  }
  function formEnlace(p) {
    const tienePrincipal = p.enlaces.some((e) => e.principal);
    return `
      <form class="torre-form-enlace" hidden autocomplete="off">
        <input name="url" type="url" placeholder="https://claude.ai/…" required />
        <input name="titulo" type="text" placeholder="Título (opcional)" maxlength="80" />
        <label><input name="principal" type="checkbox"${tienePrincipal ? "" : " checked"} /> conversación principal</label>
        <button type="submit" class="cal-btn">guardar enlace</button>
      </form>`;
  }
  function pie() {
    return `
      <div class="torre-pie">
        <button type="button" class="cal-btn" data-acc="nuevo-enlace">+ enlace</button>
        <button type="button" class="cal-btn" data-acc="nuevo-archivo">+ archivo</button>
        <input type="file" class="torre-file" multiple hidden />
      </div>`;
  }

  function tarjeta(p) {
    const principal = p.enlaces.find((e) => e.principal);
    const resto = p.enlaces.filter((e) => e !== principal);
    const portada = p.archivos.find(esImagen);
    const otros = p.archivos.filter((a) => a !== portada);
    return `
      <article class="torre-tarjeta ${esc(p.estado)}" data-id="${p.id}" data-nombre="${esc(p.nombre)}">
        ${portada ? `<img class="torre-portada" src="${urlArchivo(portada)}" alt="" data-acc="ampliar" loading="lazy" />` : ""}
        <div class="torre-cab">
          <div class="torre-inicial" style="background:${esc(p.color || "#4B5568")}">${esc((p.nombre || "?").charAt(0).toUpperCase())}</div>
          <div class="torre-nombre" data-acc="ampliar" title="Ver todo">${esc(p.nombre)}</div>
          ${selectEstado(p)}
          <button type="button" class="torre-icono" data-acc="ampliar" title="Ampliar">⤢</button>
        </div>
        ${bloqueSiguiente(p)}
        ${botonContinuar(p)}
        ${resto.length ? `<div class="torre-enlaces">${resto.map((e) => filaEnlace(e, false)).join("")}</div>` : ""}
        ${otros.length ? `<div class="torre-enlaces">${otros.slice(0, 3).map((a) => filaArchivo(a, false)).join("")}${otros.length > 3 ? `<div class="torre-mas" data-acc="ampliar">+${otros.length - 3} archivos más…</div>` : ""}</div>` : ""}
        ${!p.enlaces.length && !p.archivos.length ? `<div class="torre-sig vacio">Sin conversaciones ni archivos. Arrastra aquí un archivo.</div>` : ""}
        ${formEnlace(p)}
        ${pie()}
      </article>`;
  }

  function detalle(p) {
    const imagenes = p.archivos.filter(esImagen);
    const otros = p.archivos.filter((a) => !esImagen(a));
    return `
      <div class="torre-detalle-fondo" data-acc="cerrar">
        <article class="torre-detalle torre-tarjeta ${esc(p.estado)}" data-id="${p.id}" data-nombre="${esc(p.nombre)}">
          <div class="torre-cab">
            <div class="torre-inicial grande" style="background:${esc(p.color || "#4B5568")}">${esc((p.nombre || "?").charAt(0).toUpperCase())}</div>
            <div class="torre-nombre grande">${esc(p.nombre)}
              <small>creado ${esc(fecha(p.creado))} · última actividad ${esc(fecha(p.actualizado))}</small></div>
            ${selectEstado(p)}
            <button type="button" class="torre-icono" data-acc="cerrar" title="Cerrar (Esc)">✕</button>
          </div>
          ${bloqueSiguiente(p)}
          ${botonContinuar(p)}
          <h4>Conversaciones y enlaces (${p.enlaces.length})</h4>
          ${p.enlaces.length ? `<div class="torre-enlaces">${p.enlaces.map((e) => filaEnlace(e, true)).join("")}</div>` : `<div class="torre-sig vacio">Ninguno todavía.</div>`}
          <h4>Imágenes (${imagenes.length})</h4>
          ${imagenes.length ? `<div class="torre-galeria">${imagenes.map((a) => `
            <figure data-archivo="${a.id}">
              <a href="${urlArchivo(a)}" target="_blank" rel="noopener"><img src="${urlArchivo(a)}" alt="${esc(a.nombre)}" loading="lazy" /></a>
              <figcaption><span>${esc(a.nombre)}</span><button type="button" class="torre-icono" data-acc="quitar-archivo" title="Quitar">✕</button></figcaption>
            </figure>`).join("")}</div>` : `<div class="torre-sig vacio">Ninguna todavía.</div>`}
          <h4>Archivos (${otros.length})</h4>
          ${otros.length ? `<div class="torre-enlaces">${otros.map((a) => filaArchivo(a, true)).join("")}</div>` : `<div class="torre-sig vacio">Ninguno todavía.</div>`}
          <div class="torre-soltar">Suelta aquí archivos o usa «+ archivo» (máx. 25 MB)</div>
          ${formEnlace(p)}
          ${pie()}
        </article>
      </div>`;
  }

  function pintar() {
    pintarCuentas();
    // Re-pintar (SSE, guardar…) no debe mandar arriba la vista ampliada.
    const scrollPrevio = cuerpo.querySelector(".torre-detalle")?.scrollTop || 0;
    const visibles = proyectos
      .filter((p) => filtro === "todos" || p.estado === filtro)
      .sort((a, b) => (ORDEN[a.estado] ?? 9) - (ORDEN[b.estado] ?? 9) || String(b.actualizado).localeCompare(String(a.actualizado)));
    const avisos = (error ? `<div class="torre-error">${esc(error)}</div>` : "") +
      (aviso ? `<div class="torre-aviso">${esc(aviso)}</div>` : "");
    let html;
    if (!proyectos.length) html = `<div class="torre-vacio">Aún no hay proyectos. Crea uno arriba o pídeselo a CRISTOPHER.</div>`;
    else if (!visibles.length) html = `<div class="torre-vacio">Ningún proyecto con ese estado.</div>`;
    else html = `<div class="torre-grid">${visibles.map(tarjeta).join("")}</div>`;
    const abierto = proyectos.find((p) => p.id === expandido);
    if (!abierto) expandido = null;
    cuerpo.innerHTML = `<i class="bracket"></i>${avisos}${html}${abierto ? detalle(abierto) : ""}`;
    const det = cuerpo.querySelector(".torre-detalle");
    if (det) det.scrollTop = scrollPrevio;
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
    const card = ev.target.closest(".torre-tarjeta");
    if (!card) return;
    if (ev.target.matches("select[data-acc='estado']")) {
      error = "";
      post("/torre/proyecto", { nombre: card.dataset.nombre, estado: ev.target.value });
    } else if (ev.target.matches(".torre-file") && ev.target.files.length) {
      error = "";
      subir(card.dataset.nombre, ev.target.files);
    }
  });

  cuerpo.addEventListener("click", (ev) => {
    const el = ev.target.closest("[data-acc]");
    if (!el || el.tagName === "SELECT") return;
    const acc = el.dataset.acc;
    // El fondo de la vista ampliada cierra solo si el clic cae en el fondo, no dentro.
    if (acc === "cerrar") {
      if (el.classList.contains("torre-detalle-fondo") && ev.target !== el) return;
      expandido = null;
      return pintar();
    }
    const card = el.closest(".torre-tarjeta");
    if (!card) return;
    const nombre = card.dataset.nombre;
    error = "";
    if (acc === "ampliar") {
      expandido = Number(card.dataset.id);
      pintar();
    } else if (acc === "nuevo-enlace") {
      const f = card.querySelector(".torre-form-enlace");
      f.hidden = !f.hidden;
      if (!f.hidden) f.querySelector("input[name=url]").focus();
    } else if (acc === "nuevo-archivo") {
      card.querySelector(".torre-file").click();
    } else if (acc === "principal" || acc === "quitar") {
      const url = el.closest("[data-url]").dataset.url;
      if (acc === "principal") post("/torre/enlace", { proyecto: nombre, url, principal: true });
      else post("/torre/enlace/borrar", { proyecto: nombre, url });
    } else if (acc === "quitar-archivo") {
      post("/torre/archivo/borrar", { proyecto: nombre, id: el.closest("[data-archivo]").dataset.archivo });
    } else if (acc === "sig") {
      editarSiguiente(el, nombre);
    }
  });

  // Arrastrar archivos sobre una tarjeta (o la vista ampliada) los guarda en ese proyecto.
  cuerpo.addEventListener("dragover", (ev) => {
    const card = ev.target.closest(".torre-tarjeta");
    if (!card || !ev.dataTransfer.types.includes("Files")) return;
    ev.preventDefault();
    cuerpo.querySelectorAll(".soltando").forEach((c) => c !== card && c.classList.remove("soltando"));
    card.classList.add("soltando");
  });
  cuerpo.addEventListener("dragleave", (ev) => {
    const card = ev.target.closest(".torre-tarjeta");
    if (card && !card.contains(ev.relatedTarget)) card.classList.remove("soltando");
  });
  cuerpo.addEventListener("drop", (ev) => {
    const card = ev.target.closest(".torre-tarjeta");
    if (!card) return;
    ev.preventDefault();
    card.classList.remove("soltando");
    error = "";
    subir(card.dataset.nombre, ev.dataTransfer.files);
  });

  // Soltar un archivo fuera de una tarjeta haría que el navegador lo abra en lugar del
  // HUD: en modo torre se ignora.
  ["dragover", "drop"].forEach((t) => document.addEventListener(t, (ev) => {
    if (activo() && !ev.target.closest?.(".torre-tarjeta")) ev.preventDefault();
  }));

  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && expandido !== null && activo() && !ev.target.closest("input")) {
      expandido = null;
      pintar();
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
      if (e.key === "Escape") { e.stopPropagation(); pintar(); }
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
  window.__hudTorreSetModo = function (on) { if (on) cargar(); else expandido = null; };
  window.__hudTorreCambio = function () { if (activo()) cargar(); };

  // El snapshot SSE puede haber llegado antes de que existieran los ganchos.
  if (activo()) cargar();
})();
