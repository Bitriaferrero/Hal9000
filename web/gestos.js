/* HAL9000 · pantalla de configuración de gestos
   De momento solo edita el diccionario gesto -> función y lo guarda en
   datos/hal/gestos.json a través de /api/gestos. La detección por cámara
   se conectará más adelante. */

(() => {
  "use strict";

  // ---------------------------------------------------------------- iconos

  const SVG = (interior) =>
    '<svg viewBox="0 0 64 64" fill="none" stroke="currentColor" ' +
    'stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round" ' +
    'aria-hidden="true">' + interior + "</svg>";

  const PALMA = '<rect x="20" y="31" width="24" height="22" rx="8"/>';
  const DEDOS_PALMA =
    '<path d="M24 32V22" stroke-width="5"/>' +
    '<path d="M30 31V14" stroke-width="5"/>' +
    '<path d="M36 31V11" stroke-width="5"/>' +
    '<path d="M42 32V17" stroke-width="5"/>' +
    '<path d="M20 40 12 33" stroke-width="5"/>';

  const ICONOS = {
    puno: SVG(
      '<rect x="20" y="30" width="26" height="23" rx="8"/>' +
        '<path d="M23 31q2-6 5 0"/><path d="M29 30q2-6 5 0"/>' +
        '<path d="M35 30q2-6 5 0"/><path d="M41 31q2-6 5 0"/>' +
        '<path d="M21 40q8-1 14-3"/>'
    ),
    palma: SVG(PALMA + DEDOS_PALMA),
    pinza: SVG(
      '<rect x="20" y="31" width="24" height="22" rx="8"/>' +
        '<path d="M23 32q2-5 5 0"/><path d="M29 31q2-5 5 0"/>' +
        '<path d="M39 31V20q0-5 4-4" stroke-width="5"/>' +
        '<path d="M21 39q9-4 17-13 3-6 5-10" stroke-width="5"/>'
    ),
    "pulgar-arriba": SVG(
      '<rect x="25" y="30" width="22" height="22" rx="8"/>' +
        '<path d="M29 31q2-6 5 0"/><path d="M35 30q2-6 5 0"/>' +
        '<path d="M41 30q2-6 5 0"/>' +
        '<path d="M25 40q-7-6-8-16" stroke-width="6"/>'
    ),
    "pulgar-abajo": SVG(
      '<rect x="25" y="30" width="22" height="22" rx="8"/>' +
        '<path d="M29 31q2-6 5 0"/><path d="M35 30q2-6 5 0"/>' +
        '<path d="M41 30q2-6 5 0"/>' +
        '<path d="M25 42q-7 6-8 12" stroke-width="6"/>'
    ),
    uve: SVG(
      '<rect x="20" y="31" width="24" height="22" rx="8"/>' +
        '<path d="M34 31 30 12" stroke-width="5"/>' +
        '<path d="M41 31 45 12" stroke-width="5"/>' +
        '<path d="M23 32q2-5 5 0"/><path d="M28 31q2-5 5 0"/>' +
        '<path d="M20 40 12 33" stroke-width="5"/>'
    ),
    "tres-dedos": SVG(
      '<rect x="20" y="31" width="24" height="22" rx="8"/>' +
        '<path d="M24 32V20" stroke-width="5"/>' +
        '<path d="M30 31V14" stroke-width="5"/>' +
        '<path d="M36 31V18" stroke-width="5"/>' +
        '<path d="M42 32q2-5 5 0"/>' +
        '<path d="M20 40 12 33" stroke-width="5"/>'
    ),
    barrido: SVG(
      PALMA + DEDOS_PALMA +
        '<path d="M11 34h8M14 31l-4 3 4 3"/>' +
        '<path d="M45 34h8M50 31l4 3-4 3"/>'
    ),
  };

  // ------------------------------------------------------------- funciones

  const FUNCIONES = [
    { id: "nada", nombre: "Sin asignar" },
    { id: "silenciar", nombre: "Silenciar / reactivar audio" },
    { id: "subir", nombre: "Subir volumen" },
    { id: "bajar", nombre: "Bajar volumen" },
    { id: "volumen", nombre: "Volumen por altura de la mano" },
    { id: "captura", nombre: "Capturar pantalla" },
    { id: "play", nombre: "Reproducir / pausar música" },
    { id: "siguiente", nombre: "Siguiente canción" },
    { id: "anterior", nombre: "Canción anterior" },
    { id: "abrir", nombre: "Abrir aplicación", parametro: true },
  ];

  const DEFECTO = [
    { id: "puno", nombre: "Puño cerrado", activo: true, funcion: "silenciar", comando: "" },
    { id: "palma", nombre: "Palma abierta", activo: true, funcion: "play", comando: "" },
    { id: "pinza", nombre: "Pinza", activo: true, funcion: "volumen", comando: "" },
    { id: "pulgar-arriba", nombre: "Pulgar arriba", activo: true, funcion: "subir", comando: "" },
    { id: "pulgar-abajo", nombre: "Pulgar abajo", activo: true, funcion: "bajar", comando: "" },
    { id: "uve", nombre: "Dos dedos en uve", activo: true, funcion: "captura", comando: "" },
    { id: "tres-dedos", nombre: "Tres dedos", activo: false, funcion: "nada", comando: "" },
    { id: "barrido", nombre: "Mano lateral", activo: false, funcion: "nada", comando: "" },
  ];

  const RE_COMANDO = /^[A-Za-z0-9][A-Za-z0-9._+-]*$/;

  // ---------------------------------------------------------------- estado

  const $ = (sel) => document.querySelector(sel);
  let lista = $("#lista");
  let estado = [];
  // ids de gestos que has tocado en pantalla y aún no se han guardado
  const tocados = new Set();
  let guardando = false;

  function normalizar(datos) {
    const entrada = datos && Array.isArray(datos.gestos) ? datos.gestos : [];
    return DEFECTO.map((base) => {
      const guardado = entrada.find((g) => g && g.id === base.id) || {};
      const funcion = FUNCIONES.some((f) => f.id === guardado.funcion)
        ? guardado.funcion
        : base.funcion;
      return {
        id: base.id,
        nombre: base.nombre,
        activo: typeof guardado.activo === "boolean" ? guardado.activo : base.activo,
        funcion,
        comando: typeof guardado.comando === "string" ? guardado.comando : "",
      };
    });
  }

  function aviso(texto, malo = false) {
    const el = $("#gestos-aviso") || $("#aviso");
    if (!el) return;
    el.textContent = texto;
    el.classList.toggle("aviso-malo", malo);
    clearTimeout(aviso.t);
    if (texto && !malo) {
      aviso.t = setTimeout(() => {
        el.textContent = "";
      }, 3200);
    }
  }

  // -------------------------------------------------------------- pintado

  function crearFila(gesto) {
    const fila = document.createElement("article");
    fila.className = "gesto" + (gesto.activo ? " activo" : " inactivo");
    fila.dataset.gesto = gesto.id;

    const cajaIcono = document.createElement("div");
    cajaIcono.className = "gesto-icono";
    cajaIcono.innerHTML = ICONOS[gesto.id] || ICONOS.palma;
    fila.appendChild(cajaIcono);

    const cuerpo = document.createElement("div");
    cuerpo.className = "gesto-cuerpo";

    // línea 1: nombre + interruptor
    const fila1 = document.createElement("div");
    fila1.className = "gesto-fila";

    const nombre = document.createElement("span");
    nombre.className = "gesto-nombre";
    nombre.textContent = gesto.nombre;
    fila1.appendChild(nombre);

    const id = document.createElement("span");
    id.className = "gesto-id";
    id.textContent = gesto.id;
    fila1.appendChild(id);

    const interruptor = document.createElement("button");
    interruptor.type = "button";
    interruptor.className = "interruptor-mini";
    interruptor.setAttribute("role", "switch");
    interruptor.setAttribute("aria-checked", gesto.activo ? "true" : "false");
    interruptor.setAttribute("aria-label", "Activar o desactivar el gesto " + gesto.nombre);
    interruptor.innerHTML =
      '<span class="interruptor-mini-pista" aria-hidden="true">' +
      '<span class="interruptor-mini-bola"></span></span>';
    const textoSwitch = document.createElement("span");
    textoSwitch.textContent = "activo";
    interruptor.appendChild(textoSwitch);
    interruptor.addEventListener("click", () => {
      gesto.activo = !gesto.activo;
      tocados.add(gesto.id);
      pintar();
    });
    fila1.appendChild(interruptor);
    cuerpo.appendChild(fila1);

    // línea 2: función + parámetro + probar
    const fila2 = document.createElement("div");
    fila2.className = "gesto-accion";

    const etiqueta = document.createElement("label");
    etiqueta.className = "etiqueta-campo";
    etiqueta.textContent = "Función";
    const idSelect = "funcion-" + gesto.id;
    etiqueta.setAttribute("for", idSelect);
    fila2.appendChild(etiqueta);

    const select = document.createElement("select");
    select.className = "desplegable";
    select.id = idSelect;
    for (const f of FUNCIONES) {
      const opt = document.createElement("option");
      opt.value = f.id;
      opt.textContent = f.nombre;
      select.appendChild(opt);
    }
    select.value = gesto.funcion;
    fila2.appendChild(select);

    const campo = document.createElement("input");
    campo.type = "text";
    campo.className = "campo-app";
    campo.placeholder = "comando, p. ej. firefox";
    campo.spellcheck = false;
    campo.setAttribute("aria-label", "Comando a abrir con el gesto " + gesto.nombre);
    campo.value = gesto.comando;
    const esAbrir = () => gesto.funcion === "abrir";
    campo.classList.toggle("oculto", !esAbrir());

    const probar = document.createElement("button");
    probar.type = "button";
    probar.className = "boton-mini";
    probar.textContent = "Probar";
    probar.hidden = !esAbrir();

    select.addEventListener("change", () => {
      gesto.funcion = select.value;
      tocados.add(gesto.id);
      campo.classList.toggle("oculto", !esAbrir());
      probar.hidden = !esAbrir();
    });

    campo.addEventListener("input", () => {
      gesto.comando = campo.value.trim();
      tocados.add(gesto.id);
    });

    probar.addEventListener("click", () => probarComando(gesto.comando));

    fila2.appendChild(campo);
    fila2.appendChild(probar);
    cuerpo.appendChild(fila2);

    fila.appendChild(cuerpo);
    return fila;
  }

  function pintar() {
    lista.textContent = "";
    const frag = document.createDocumentFragment();
    for (const gesto of estado) frag.appendChild(crearFila(gesto));
    lista.appendChild(frag);
  }

  // ----------------------------------------------------------- conexión ws

  let sock = null;
  let abriendo = null;
  let secuencia = 0;
  const pendientes = new Map();

  function urlSocket() {
    const protocolo = location.protocol === "https:" ? "wss" : "ws";
    return protocolo + "://" + location.host + "/ws";
  }

  function conectar() {
    if (sock && sock.readyState === WebSocket.OPEN) return Promise.resolve(sock);
    if (abriendo) return abriendo;
    abriendo = new Promise((resolve, reject) => {
      const ws = new WebSocket(urlSocket());
      sock = ws;
      ws.addEventListener("open", () => {
        abriendo = null;
        resolve(ws);
      });
      ws.addEventListener("error", () => {
        abriendo = null;
        reject(new Error("sin conexión"));
      });
      ws.addEventListener("close", () => {
        abriendo = null;
        sock = null;
        for (const { rechazar } of pendientes.values()) rechazar(new Error("cerrado"));
        pendientes.clear();
      });
      ws.addEventListener("message", (evento) => {
        let datos;
        try {
          datos = JSON.parse(evento.data);
        } catch {
          return;
        }
        if (!datos || typeof datos.id !== "number") return;
        const espera = pendientes.get(datos.id);
        if (!espera) return;
        pendientes.delete(datos.id);
        clearTimeout(espera.tiempo);
        espera.resolver(datos);
      });
    });
    return abriendo;
  }

  async function pedir(mensaje, ms = 8000) {
    const ws = await conectar();
    const id = ++secuencia;
    return new Promise((resolve, reject) => {
      const tiempo = setTimeout(() => {
        pendientes.delete(id);
        reject(new Error("sin respuesta"));
      }, ms);
      pendientes.set(id, { resolver: resolve, rechazar: reject, tiempo });
      ws.send(JSON.stringify({ ...mensaje, id }));
    });
  }

  // ---------------------------------------------------------------- guardar

  async function probarComando(comando) {
    if (!RE_COMANDO.test(comando)) {
      aviso("comando no válido", true);
      return;
    }
    try {
      const r = await pedir({ tipo: "gestos_probar", comando });
      if (r.ok) aviso("abierto " + comando);
      else aviso(r.error || "no se pudo abrir " + comando, true);
    } catch {
      aviso("sin conexión con el servidor", true);
    }
  }

  async function leerServidor() {
    const r = await pedir({ tipo: "gestos_leer" }, 4000);
    if (!r.ok) throw new Error(r.error || "error");
    return { ilegible: !!r.ilegible, lista: normalizar({ gestos: r.gestos }) };
  }

  function clave(lista) {
    return JSON.stringify(
      lista.map((g) => [g.id, !!g.activo, g.funcion, g.comando || ""])
    );
  }

  function iguales(a, b) {
    return clave(a) === clave(b);
  }

  // mezcla lo que hay en el servidor con lo que has tocado aquí sin guardar
  function fusionar(remoto) {
    return remoto.map((r) => {
      if (!tocados.has(r.id)) return r;
      return estado.find((g) => g.id === r.id) || r;
    });
  }

  async function cargar() {
    // solo la primera vez: pinta los valores de fábrica para que no salga vacío
    if (!estado.length) {
      estado = normalizar(null);
      pintar();
    }
    try {
      const { ilegible, lista: remoto } = await leerServidor();
      if (ilegible) {
        aviso("el gestos.json no se puede leer: corrígelo antes de guardar", true);
        return;
      }
      const mezcla = fusionar(remoto);
      if (!iguales(mezcla, estado)) {
        estado = mezcla;
        pintar();
      }
      if (!tocados.size) aviso("cargado");
    } catch {
      aviso("sin servidor: valores por defecto", true);
    }
  }

  // si editas el gestos.json a mano, la ventana abierta lo recoge sola
  async function refrescar() {
    if (tocados.size || guardando) return;
    const capa = $("#gestos-capa");
    if (capa && capa.hidden) return;
    try {
      const { ilegible, lista: remoto } = await leerServidor();
      if (ilegible || tocados.size || guardando) return;
      if (!iguales(remoto, estado)) {
        estado = remoto;
        pintar();
        aviso("recargado: el gestos.json ha cambiado");
      }
    } catch {
      /* en silencio: ya avisará al abrir o al guardar */
    }
  }

  // lee lo que hay ahora mismo en los controles de pantalla y lo lleva a estado
  function sincronizar() {
    if (!lista) return;
    for (const fila of lista.querySelectorAll(".gesto")) {
      const id = fila.dataset.gesto;
      const gesto = estado.find((g) => g.id === id);
      if (!gesto) continue;
      const select = fila.querySelector(".desplegable");
      const campo = fila.querySelector(".campo-app");
      if (select && FUNCIONES.some((f) => f.id === select.value)) {
        gesto.funcion = select.value;
      }
      if (campo) gesto.comando = campo.value.trim();
    }
  }

  function descargarJson() {
    const blob = new Blob([JSON.stringify({ version: 1, gestos: estado }, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "gestos.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }

  async function guardar() {
    if (guardando) return;
    sincronizar();
    for (const gesto of estado) {
      if (gesto.funcion === "abrir" && !RE_COMANDO.test(gesto.comando)) {
        aviso("falta un comando válido en " + gesto.nombre, true);
        const fila = lista && lista.querySelector('[data-gesto="' + gesto.id + '"]');
        const campo = fila && fila.querySelector(".campo-app");
        if (campo && !campo.classList.contains("oculto")) campo.focus();
        return;
      }
    }
    const enviado = estado.map((g) => ({
      id: g.id,
      activo: !!g.activo,
      funcion: g.funcion,
      comando: g.comando || "",
    }));
    guardando = true;
    try {
      const r = await pedir({ tipo: "gestos_guardar", gestos: enviado });
      if (!r.ok) {
        aviso(r.error || "no se pudo guardar", true);
        return;
      }
      window.dispatchEvent(new CustomEvent("hal-gestos-guardados"));
      tocados.clear();
      // comprueba qué ha quedado realmente escrito en el json
      let guardado = null;
      try {
        const leido = await leerServidor();
        if (!leido.ilegible) guardado = leido.lista;
      } catch {
        guardado = null;
      }
      if (tocados.size) {
        // has vuelto a tocar algo mientras se comprobaba: no te lo piso
        aviso("guardado en datos/hal/gestos.json");
        return;
      }
      if (guardado && !iguales(guardado, enviado)) {
        estado = guardado;
        pintar();
        aviso("guardado, pero el json no coincide con lo enviado", true);
        return;
      }
      estado = guardado || normalizar({ gestos: r.gestos || enviado });
      pintar();
      aviso("guardado en datos/hal/gestos.json");
    } catch {
      descargarJson();
      aviso("sin servidor: te he descargado gestos.json", true);
    } finally {
      guardando = false;
    }
  }

  // --------------------------------------------------------------- arranque

  const bGuardar = $("#guardar");
  const bRestaurar = $("#restaurar");

  if (bGuardar) bGuardar.addEventListener("click", guardar);
  if (bRestaurar) {
    bRestaurar.addEventListener("click", () => {
      estado = normalizar(null);
      tocados.clear();
      for (const g of estado) tocados.add(g.id);
      pintar();
      aviso("valores por defecto, pulsa guardar");
    });
  }

  function recargar() {
    tocados.clear();
    return cargar();
  }

  setInterval(refrescar, 2500);
  window.addEventListener("focus", refrescar);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) refrescar();
  });

  cargar();
  window.HALGestos = { recargar };
})();
