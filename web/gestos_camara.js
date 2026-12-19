/* HAL9000 · gestos con la cámara (MediaPipe Hand Landmarker)
   Dibuja el esqueleto de la mano sobre la imagen, reconoce gestos y:
   - los gestos normales los manda al backend para ejecutar su función;
   - si un gesto tiene asignado "volumen", se usa como control continuo:
     la altura de la mano fija el volumen mientras se mantiene el gesto;
   - detecta el barrido lateral (mano abierta) como gesto "barrido". */

(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);

  const video = $("#vision-video");
  const lienzo = $("#gestos-lienzo");
  const boton = $("#gestos-boton");
  const detalle = $("#gestos-detalle");

  if (!video || !lienzo || !boton) return;

  const ctx = lienzo.getContext("2d");

  const CONEXIONES = [
    [0, 1], [1, 2], [2, 3], [3, 4],
    [0, 5], [5, 6], [6, 7], [7, 8],
    [5, 9], [9, 10], [10, 11], [11, 12],
    [9, 13], [13, 14], [14, 15], [15, 16],
    [13, 17], [17, 18], [18, 19], [19, 20],
    [0, 17],
  ];

  const VERSION = "0.10.14";
  const CDN = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@" + VERSION;
  const MODELO =
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/" +
    "hand_landmarker/float16/1/hand_landmarker.task";

  const estado = {
    activo: false,
    cargando: false,
    landmarker: null,
    mapa: new Map(),
    gesto: "",
    acumulando: "",
    desde: 0,
    enfriarHasta: 0,
    ultimoGesto: "",
    ultimoGestoVisto: 0,
    candidato: "",
    candidatoDesde: 0,
    ultimoGestoDisparado: "",
    ultimoDisparo: 0,
    ultimoCuadro: 0,
    ultimoDibujo: 0,
    rgb: "255, 176, 0",
    ultimoTema: 0,
    ultimoAviso: "",
    // volumen continuo
    volumenEnviado: -1,
    ultimoVolumen: 0,
    // barrido
    muestras: [],
    bloquearPalma: false,
    pidiendoMapa: false,
  };

  // --------------------------------------------------------------- avisos

  function mostrar(texto, apagado = false) {
    if (!detalle) return;
    if (estado.ultimoAviso === texto && !apagado) {
      /* mismo texto: nada que hacer */
    } else {
      detalle.textContent = texto;
    }
    estado.ultimoAviso = texto;
    detalle.classList.toggle("apagado", apagado);
  }

  // ------------------------------------------------------------------ ws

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

  function soltar(mensaje) {
    conectar()
      .then((ws) => ws.send(JSON.stringify(mensaje)))
      .catch(() => {});
  }

  async function cargarMapa() {
    if (estado.pidiendoMapa) return;
    estado.pidiendoMapa = true;
    try {
      const r = await pedir({ tipo: "gestos_leer" }, 4000);
      if (r && r.ok) {
        const nueva = new Map();
        for (const g of r.gestos || []) {
          if (g && g.id) nueva.set(g.id, g);
        }
        estado.mapa = nueva;
      }
    } catch {
      /* si falla una recarga, se queda el mapa anterior */
    } finally {
      estado.pidiendoMapa = false;
    }
  }

  function asignado(gesto) {
    const g = estado.mapa.get(gesto);
    return g && g.activo && g.funcion && g.funcion !== "nada" ? g : null;
  }

  function esVolumen(gesto) {
    const g = asignado(gesto);
    return !!(g && g.funcion === "volumen");
  }

  async function disparar(gesto) {
    const g = asignado(gesto);
    if (!g) {
      mostrar(gesto.toUpperCase() + " · sin asignar", true);
      return;
    }
    try {
      const r = await pedir({ tipo: "gesto", gesto }, 4000);
      mostrar(r.ok ? gesto.toUpperCase() + " · " + g.funcion : "error", !r.ok);
    } catch {
      mostrar(gesto.toUpperCase() + " · sin conexión", true);
    }
  }

  // ---------------------------------------------------------- mediapipe

  async function cargarLandmarker() {
    if (estado.landmarker) return estado.landmarker;
    const vision = await import(CDN + "/vision_bundle.mjs");
    const archivos = await vision.FilesetResolver.forVisionTasks(CDN + "/wasm");
    const opciones = (delegado) => ({
      baseOptions: { modelAssetPath: MODELO, delegate: delegado },
      runningMode: "VIDEO",
      numHands: 1,
      minHandDetectionConfidence: 0.6,
      minHandPresenceConfidence: 0.6,
      minTrackingConfidence: 0.5,
    });
    try {
      estado.landmarker = await vision.HandLandmarker.createFromOptions(
        archivos, opciones("GPU")
      );
    } catch {
      estado.landmarker = await vision.HandLandmarker.createFromOptions(
        archivos, opciones("CPU")
      );
    }
    return estado.landmarker;
  }

  // ------------------------------------------------------------- geometría

  const distancia = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

  function clasificar(p) {
    const muneca = p[0];
    // escala de la mano en la imagen (muñeca a nudillo del corazón)
    const escala = Math.max(distancia(p[0], p[9]), 0.05);

    const extendidos = [];
    for (let i = 0; i < 4; i++) {
      const pip = p[6 + i * 4];
      const tip = p[8 + i * 4];
      extendidos.push(distancia(tip, muneca) > distancia(pip, muneca) * 1.12);
    }
    const cuenta = extendidos.filter(Boolean).length;
    const pulgarExt = distancia(p[4], p[5]) > distancia(p[2], p[5]) * 1.15;

    // pinza: yema del índice y del pulgar casi juntas, resto cerrados
    if (distancia(p[4], p[8]) < escala * 0.45 && cuenta <= 1) return "pinza";

    if (cuenta === 0) {
      if (pulgarExt) {
        if (p[4].y < muneca.y - escala * 0.35) return "pulgar-arriba";
        if (p[4].y > muneca.y + escala * 0.35) return "pulgar-abajo";
      }
      return "puno";
    }
    if (cuenta === 4) return "palma";
    if (cuenta === 2 && extendidos[0] && extendidos[1]) return "uve";
    if (cuenta === 3) return "tres-dedos";
    return "";
  }

  // estabiliza el gesto: aguanta parpadeos de un cuadro y exige unos 110 ms
  // para aceptar un cambio a otro gesto distinto
  function gestoEstable(bruto, ms) {
    if (bruto) {
      if (!estado.ultimoGesto || ms - estado.ultimoGestoVisto > 260) {
        estado.ultimoGesto = bruto;
        estado.ultimoGestoVisto = ms;
        estado.candidato = "";
        return bruto;
      }
      if (bruto === estado.ultimoGesto) {
        estado.ultimoGestoVisto = ms;
        estado.candidato = "";
        return bruto;
      }
      if (estado.candidato !== bruto) {
        estado.candidato = bruto;
        estado.candidatoDesde = ms;
      }
      if (ms - estado.candidatoDesde >= 110) {
        estado.ultimoGesto = bruto;
        estado.ultimoGestoVisto = ms;
        estado.candidato = "";
        return bruto;
      }
      return estado.ultimoGesto;
    }
    if (estado.ultimoGesto && ms - estado.ultimoGestoVisto <= 220) {
      return estado.ultimoGesto;
    }
    estado.ultimoGesto = "";
    estado.candidato = "";
    return "";
  }

  function enviarGestoRapido(gesto) {
    soltar({ tipo: "gesto", gesto });
  }

  // barrido: mano abierta moviéndose de lado a lado deprisa
  function detectarBarrido(pts, ms) {
    const x = pts[0].x;
    estado.muestras.push({ x, t: ms });
    while (estado.muestras.length && ms - estado.muestras[0].t > 420) {
      estado.muestras.shift();
    }
    if (estado.muestras.length < 3) return false;

    const primera = estado.muestras[0];
    const ultima = estado.muestras[estado.muestras.length - 1];
    const recorrido = ultima.x - primera.x;
    if (Math.abs(recorrido) < 0.28) return false;

    const direccion = Math.sign(recorrido);
    for (let i = 1; i < estado.muestras.length; i++) {
      const salto = estado.muestras[i].x - estado.muestras[i - 1].x;
      if (Math.sign(salto) === -direccion && Math.abs(salto) > 0.07) return false;
    }

    estado.muestras = [];
    return true;
  }

  function medirLienzo() {
    const cw = lienzo.clientWidth;
    const ch = lienzo.clientHeight;
    const vw = video.videoWidth;
    const vh = video.videoHeight;
    if (!cw || !ch || !vw || !vh) return null;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const ancho = Math.round(cw * dpr);
    const alto = Math.round(ch * dpr);
    if (lienzo.width !== ancho || lienzo.height !== alto) {
      lienzo.width = ancho;
      lienzo.height = alto;
    }

    const escala = Math.max(cw / vw, ch / vh);
    const ox = (vw * escala - cw) / 2;
    const oy = (vh * escala - ch) / 2;
    return { cw, ch, dpr, escala, ox, oy, vw, vh };
  }

  function aLienzo(p, m) {
    return [p.x * m.vw * m.escala - m.ox, p.y * m.vh * m.escala - m.oy];
  }

  function limpiar() {
    if (estado.ultimoDibujo === 0) return;
    const m = medirLienzo();
    if (!m) return;
    ctx.setTransform(m.dpr, 0, 0, m.dpr, 0, 0);
    ctx.clearRect(0, 0, m.cw, m.ch);
    estado.ultimoDibujo = 0;
  }

  function dibujar(pts, ms) {
    const m = medirLienzo();
    if (!m) return;
    estado.ultimoDibujo = ms;

    if (ms - estado.ultimoTema > 800) {
      estado.ultimoTema = ms;
      const valor = getComputedStyle(document.documentElement)
        .getPropertyValue("--tema-rgb")
        .trim();
      if (valor) estado.rgb = valor;
    }
    const rgb = estado.rgb;

    ctx.setTransform(m.dpr, 0, 0, m.dpr, 0, 0);
    ctx.clearRect(0, 0, m.cw, m.ch);
    if (!pts) return;

    ctx.lineWidth = 2;
    ctx.strokeStyle = "rgba(" + rgb + ", 0.85)";
    ctx.shadowColor = "rgba(" + rgb + ", 0.55)";
    ctx.shadowBlur = 6;
    ctx.beginPath();
    for (const [a, b] of CONEXIONES) {
      const [x1, y1] = aLienzo(pts[a], m);
      const [x2, y2] = aLienzo(pts[b], m);
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
    }
    ctx.stroke();

    ctx.shadowBlur = 0;
    ctx.fillStyle = "#fff4d6";
    for (const p of pts) {
      const [x, y] = aLienzo(p, m);
      ctx.beginPath();
      ctx.arc(x, y, 2.6, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // ---------------------------------------------------------- volumen continuo

  function volumenDesdeAltura(pts) {
    // 0.88 abajo del todo = 0 %, 0.16 arriba = 100 % (altura de la muñeca)
    const y = pts[0].y;
    const nivel = ((0.88 - y) / (0.88 - 0.16)) * 100;
    return Math.max(0, Math.min(100, Math.round(nivel)));
  }

  function mandarVolumen(nivel, ms) {
    if (nivel === estado.volumenEnviado) return;
    if (ms - estado.ultimoVolumen < 160) return;
    estado.volumenEnviado = nivel;
    estado.ultimoVolumen = ms;
    soltar({ tipo: "volumen_nivel", valor: nivel });
  }

  // ------------------------------------------------------------- bucle

  function siguienteCuadro(ms) {
    if (!estado.activo) return;

    const visionActiva = window.HALVision && window.HALVision.activa;
    const listo = estado.landmarker && visionActiva && video.readyState >= 2;

    if (!listo) {
      limpiar();
      if (!visionActiva) mostrar("sin cámara · enciende Visión", true);
      return;
    }

    // ~15 análisis por segundo, suficiente y deja respirar la CPU
    if (ms - estado.ultimoCuadro < 66) return;
    estado.ultimoCuadro = ms;

    let resultado;
    try {
      resultado = estado.landmarker.detectForVideo(video, ms);
    } catch {
      return;
    }

    const manos = (resultado && resultado.landmarks) || [];
    const pts = manos.length ? manos[0] : null;

    if (!pts) {
      dibujar(null, ms);
      // si la mano parpadea un instante no rompemos la pulsación en curso
      if (estado.ultimoGesto && ms - estado.ultimoGestoVisto <= 240) {
        mostrar("…", true);
        return;
      }
      estado.acumulando = "";
      estado.gesto = "";
      estado.ultimoGesto = "";
      estado.candidato = "";
      estado.muestras = [];
      estado.bloquearPalma = false;
      estado.volumenEnviado = -1;
      mostrar("sin mano", true);
      return;
    }

    dibujar(pts, ms);

    const bruto = clasificar(pts);
    const gesto = gestoEstable(bruto, ms);

    // --- modo continuo: volumen por altura de la mano ---------------------
    if (gesto && esVolumen(gesto)) {
      estado.acumulando = "";
      estado.gesto = gesto;
      estado.muestras = [];
      const nivel = volumenDesdeAltura(pts);
      mandarVolumen(nivel, ms);
      mostrar("VOLUMEN " + nivel + "%");
      return;
    } else if (estado.volumenEnviado !== -1) {
      estado.volumenEnviado = -1;
    }

    // --- barrido lateral con la mano abierta ------------------------------
    if (gesto === "palma") {
      if (estado.bloquearPalma) {
        // tras un barrido no queremos que la palma quieta dispare "play"
        estado.acumulando = "";
        mostrar("BARRIDO", true);
        return;
      }
      if (asignado("barrido") && detectarBarrido(pts, ms)) {
        estado.acumulando = "";
        estado.gesto = "";
        estado.muestras = [];
        estado.bloquearPalma = true;
        estado.ultimoGestoDisparado = "barrido";
        estado.ultimoDisparo = ms;
        disparar("barrido");
        return;
      }
    } else {
      estado.muestras = [];
      estado.bloquearPalma = false;
    }

    if (gesto !== estado.gesto) {
      estado.gesto = gesto;
      estado.acumulando = gesto;
      estado.desde = ms;
    }

    if (!gesto) {
      mostrar("mano detectada", true);
      return;
    }

    const g = asignado(gesto);
    const repetible = !!(g && (g.funcion === "subir" || g.funcion === "bajar"));
    const espera = repetible ? 300 : 420;

    if (gesto === estado.acumulando && ms - estado.desde >= espera) {
      if (repetible) {
        // mantener el pulgar sube o baja de 5 en 5 sin parar, con 180 ms
        if (
          estado.ultimoGestoDisparado !== gesto ||
          ms - estado.ultimoDisparo >= 180
        ) {
          estado.ultimoGestoDisparado = gesto;
          estado.ultimoDisparo = ms;
          enviarGestoRapido(gesto);
        }
        mostrar(g.funcion === "subir" ? "SUBIENDO" : "BAJANDO");
        return;
      }
      const mismoReciente =
        estado.ultimoGestoDisparado === gesto &&
        ms - estado.ultimoDisparo < 1200;
      if (!mismoReciente) {
        estado.acumulando = "";
        estado.ultimoGestoDisparado = gesto;
        estado.ultimoDisparo = ms;
        disparar(gesto);
        return;
      }
    }

    mostrar("… " + gesto.toUpperCase(), true);
  }

  function animar(ms) {
    try {
      siguienteCuadro(ms);
    } catch {
      /* nada */
    }
    requestAnimationFrame(animar);
  }

  // ------------------------------------------------------------- arranque

  async function activar() {
    if (estado.activo || estado.cargando) return;
    estado.cargando = true;
    mostrar("cargando detector…", true);

    // la cámara tiene que estar encendida
    if (window.HALVision && !window.HALVision.activa) {
      try {
        await window.HALVision.encender();
      } catch {
        /* nada */
      }
      if (!window.HALVision.activa) {
        estado.cargando = false;
        mostrar("sin cámara", true);
        return;
      }
    }

    try {
      await cargarLandmarker();
      await cargarMapa();
      estado.activo = true;
      boton.setAttribute("aria-checked", "true");
      mostrar("buscando mano…");
    } catch {
      estado.cargando = false;
      boton.setAttribute("aria-checked", "false");
      mostrar("no se pudo cargar el detector (¿sin internet?)", true);
      return;
    }
    estado.cargando = false;
  }

  function desactivar() {
    estado.activo = false;
    estado.acumulando = "";
    estado.gesto = "";
    estado.ultimoGesto = "";
    estado.candidato = "";
    estado.ultimoGestoDisparado = "";
    estado.ultimoDisparo = 0;
    estado.muestras = [];
    estado.bloquearPalma = false;
    estado.volumenEnviado = -1;
    boton.setAttribute("aria-checked", "false");
    limpiar();
    mostrar("");
  }

  boton.addEventListener("click", () => {
    if (estado.activo) desactivar();
    else activar();
  });

  // si apagan la cámara, se limpia el dibujo
  const visionBoton = $("#vision-boton");
  if (visionBoton) {
    visionBoton.addEventListener("click", () => {
      setTimeout(() => {
        if (!(window.HALVision && window.HALVision.activa)) limpiar();
      }, 50);
    });
  }

  window.addEventListener("hal-gestos-guardados", () => {
    if (estado.activo) cargarMapa();
  });

  // si cambias la asignación en /gestos.html se aplica sin recargar
  setInterval(() => {
    if (estado.activo) cargarMapa();
  }, 4000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && estado.activo) cargarMapa();
  });

  mostrar("");
  requestAnimationFrame(animar);
})();
