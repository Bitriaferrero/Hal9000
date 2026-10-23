(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);

  const estado = {
    conectado: false,
    pensando: false,
    ojo: {
      nivel: 0,
      objetivo: 0,
      hablando: false,
      escuchando: false,
      microAlto: 0,
      finVoz: 0,
      modo: "",
    },
  };

  const ICONO_ALTAVOZ =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M4 9.5v5a1 1 0 0 0 1 1h2.6l3.6 3.1a.8.8 0 0 0 1.3-.6V6a.8.8 0 0 0-1.3-.6L7.6 8.5H5a1 1 0 0 0-1 1Z"/>' +
    '<path d="M16.2 8.6a4.8 4.8 0 0 1 0 6.8"/>' +
    '<path d="M18.8 6a8.4 8.4 0 0 1 0 12"/>' +
    "</svg>";

  // ---------------------------------------------------------------- conexión

  let ws = null;
  let reintento = 0;
  let temporizador = null;

  function urlSocket() {
    const protocolo = location.protocol === "https:" ? "wss" : "ws";
    return protocolo + "://" + location.host + "/ws";
  }

  function conectar() {
    clearTimeout(temporizador);
    ws = new WebSocket(urlSocket());

    ws.addEventListener("open", () => {
      reintento = 0;
      estado.conectado = true;
      actualizarConexion(true);
      avisar("");
    });

    ws.addEventListener("message", (evento) => {
      let datos;
      try {
        datos = JSON.parse(evento.data);
      } catch {
        return;
      }
      manejar(datos);
    });

    ws.addEventListener("close", () => {
      estado.conectado = false;
      actualizarConexion(false);
      programarReintento();
    });

    ws.addEventListener("error", () => {
      try {
        ws.close();
      } catch {
        /* nada */
      }
    });
  }

  function programarReintento() {
    reintento = Math.min(reintento + 1, 6);
    const espera = Math.min(500 * 2 ** (reintento - 1), 5000);
    avisar("reconectando…", 0);
    temporizador = setTimeout(conectar, espera);
  }

  function enviar(datos) {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      avisar("sin conexión con HAL", 2400);
      return false;
    }
    ws.send(JSON.stringify(datos));
    return true;
  }

  function manejar(datos) {
    switch (datos.tipo) {
      case "historial":
        pintarHistorial(datos.mensajes || []);
        break;
      case "mensaje":
        agregarMensaje(datos);
        break;
      case "pensando":
        ponerPensando(!!datos.activo);
        break;
      case "estado":
        actualizarEstado(datos);
        break;
      case "limpiado":
        pintarHistorial([]);
        avisar("memoria borrada", 2600);
        break;
      case "ondas":
        recibirOndas(datos);
        break;
      case "hablando":
        if (!datos.ok) avisar("no se pudo enviar la voz", 2600);
        break;
      default:
        break;
    }
  }

  function actualizarConexion(ok) {
    const caja = $("#estado");
    caja.classList.toggle("ok", ok);
    caja.classList.toggle("ko", !ok);
    $("#estado-texto").textContent = ok ? "en línea" : "sin conexión";
    $("#enviar").disabled = !ok || estado.pensando;
  }

  function actualizarEstado(datos) {
    if (datos.modelo) {
      $("#ficha-modelo").textContent = datos.modelo;
      $("#ficha-modelo").title = datos.modelo;
    }
    if (datos.sesion) {
      const corta = String(datos.sesion).replace(/^ses_/, "").slice(0, 12);
      $("#ficha-sesion").textContent = corta;
      $("#ficha-sesion").title = datos.sesion;
    } else {
      $("#ficha-sesion").textContent = "—";
    }

    if (typeof datos.ocupado === "boolean") {
      ponerPensando(datos.ocupado);
    }

    const detalles = [];
    if (datos.servidor === false) detalles.push("servidor caído");
    if (datos.daemon === false) detalles.push("voz parada");
    if (datos.puente === true) detalles.push("puente de voz activo");
    if (detalles.length) avisar(detalles.join(" · "), 3200);
  }

  function ponerPensando(activo) {
    estado.pensando = activo;
    $("#pensando").hidden = !activo;
    $("#enviar").disabled = !estado.conectado || activo;
  }

  let temporizadorAviso = null;

  function avisar(texto, ms = 2600) {
    const el = $("#aviso");
    el.textContent = texto;
    clearTimeout(temporizadorAviso);
    if (texto && ms > 0) {
      temporizadorAviso = setTimeout(() => {
        el.textContent = "";
      }, ms);
    }
  }

  // ------------------------------------------------------------ conversación

  const cajaMensajes = $("#mensajes");
  const vacio = $("#vacio");

  function formatoHora(ts) {
    const fecha = ts ? new Date(ts) : new Date();
    return fecha.toLocaleTimeString("es-ES", {
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function mostrarVacio(mostrar) {
    if (mostrar) {
      if (!vacio.isConnected) cajaMensajes.appendChild(vacio);
    } else if (vacio.isConnected) {
      vacio.remove();
    }
  }

  function crearMensaje(datos, animar = false) {
    const contenedor = document.createElement("div");
    contenedor.className =
      "mensaje " + (datos.rol || "hal") + (animar ? " nuevo" : "");

    const burbuja = document.createElement("div");
    burbuja.className = "burbuja";
    burbuja.textContent = datos.texto;
    contenedor.appendChild(burbuja);

    const meta = document.createElement("div");
    meta.className = "meta";

    const hora = document.createElement("span");
    hora.textContent = formatoHora(datos.ts);
    meta.appendChild(hora);

    if (datos.rol === "hal") {
      const boton = document.createElement("button");
      boton.type = "button";
      boton.className = "hablar";
      boton.title = "Escuchar esta respuesta";
      boton.setAttribute("aria-label", "Escuchar esta respuesta");
      boton.innerHTML = ICONO_ALTAVOZ;
      boton.addEventListener("click", () => pedirHablar(datos.texto, boton));
      meta.appendChild(boton);
    }

    contenedor.appendChild(meta);
    return contenedor;
  }

  function alFondo() {
    return (
      cajaMensajes.scrollHeight -
        cajaMensajes.scrollTop -
        cajaMensajes.clientHeight <
      140
    );
  }

  function agregarMensaje(datos) {
    const seguir = alFondo();
    mostrarVacio(false);
    cajaMensajes.appendChild(crearMensaje(datos, true));
    if (seguir) cajaMensajes.scrollTop = cajaMensajes.scrollHeight;
  }

  function pintarHistorial(mensajes) {
    cajaMensajes.querySelectorAll(".mensaje").forEach((el) => el.remove());
    if (!mensajes.length) {
      mostrarVacio(true);
      return;
    }
    mostrarVacio(false);
    const fragmento = document.createDocumentFragment();
    for (const mensaje of mensajes) {
      fragmento.appendChild(crearMensaje(mensaje));
    }
    cajaMensajes.appendChild(fragmento);
    cajaMensajes.scrollTop = cajaMensajes.scrollHeight;
  }

  function pedirHablar(texto, boton) {
    if (!enviar({ tipo: "hablar", texto })) return;
    boton.classList.add("sonando");
    setTimeout(() => boton.classList.remove("sonando"), 900);
    ponerValor("hal-estado", "hablando", true);
    setTimeout(() => {
      if (!ondas.hal.datos) ponerValor("hal-estado", "en espera", false);
    }, 2600);
  }

  // ------------------------------------------------------------------ borrar

  const botonBorrar = $("#borrar");
  let borrarArmado = false;
  let temporizadorBorrar = null;

  function desarmarBorrar() {
    borrarArmado = false;
    clearTimeout(temporizadorBorrar);
    botonBorrar.textContent = "Borrar memoria";
    botonBorrar.classList.remove("peligro");
  }

  botonBorrar.addEventListener("click", () => {
    if (!borrarArmado) {
      borrarArmado = true;
      botonBorrar.textContent = "¿Borrar?";
      botonBorrar.classList.add("peligro");
      temporizadorBorrar = setTimeout(desarmarBorrar, 3500);
      return;
    }
    desarmarBorrar();
    enviar({ tipo: "borrar" });
  });

  // ------------------------------------------------------------------ entrada

  const campo = $("#texto");

  function ajustarTexto() {
    campo.style.height = "auto";
    campo.style.height = Math.min(campo.scrollHeight, 132) + "px";
  }

  campo.addEventListener("input", ajustarTexto);

  campo.addEventListener("keydown", (evento) => {
    if (evento.key === "Enter" && !evento.shiftKey) {
      evento.preventDefault();
      $("#formulario").requestSubmit();
    }
  });

  $("#formulario").addEventListener("submit", (evento) => {
    evento.preventDefault();
    if (estado.pensando) {
      avisar("HAL está pensando…", 1500);
      return;
    }
    const texto = campo.value.trim();
    if (!texto) return;
    if (!enviar({ tipo: "chat", texto })) return;
    campo.value = "";
    ajustarTexto();
    campo.focus();
  });

  // -------------------------------------------------------------------- ojo

  const ojoCanvas = $("#ojo");
  const ojoCtx = ojoCanvas.getContext("2d");

  function ajustarOjo() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const ancho = ojoCanvas.clientWidth;
    if (!ancho) return null;
    const px = Math.round(ancho * dpr);
    if (ojoCanvas.width !== px || ojoCanvas.height !== px) {
      ojoCanvas.width = px;
      ojoCanvas.height = px;
    }
    return { ancho, dpr };
  }

  let ultimoMsOjo = 0;

  function ponerModoOjo(modo) {
    if (estado.ojo.modo === modo) return;
    estado.ojo.modo = modo;
    const etiqueta = document.getElementById("ojo-modo");
    const caja = document.getElementById("ojo-caja");
    if (etiqueta) {
      etiqueta.textContent = modo === "reposo" ? "en reposo" : modo;
      etiqueta.className = "ojo-modo " + modo;
    }
    if (caja) {
      caja.classList.remove("reposo", "escuchando", "hablando", "pensando");
      caja.classList.add(modo);
    }
  }

  function dibujarOjo(ms) {
    const medida = ajustarOjo();
    if (!medida) return;

    const { ancho, dpr } = medida;
    const ctx = ojoCtx;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, ancho, ancho);

    const cx = ancho / 2;
    const cy = ancho / 2;
    const R = ancho / 2;
    const t = ms / 1000;

    const dt = ultimoMsOjo
      ? Math.min(0.1, (ms - ultimoMsOjo) / 1000)
      : 1 / 60;
    ultimoMsOjo = ms;

    const pensando = estado.pensando;
    const hablando = estado.ojo.hablando;
    const escuchando = estado.ojo.escuchando && !hablando;
    const modo = pensando
      ? "pensando"
      : hablando
        ? "hablando"
        : escuchando
          ? "escuchando"
          : "reposo";
    ponerModoOjo(modo);

    // subida rápida y caída lenta: la voz mueve el ojo sin que parpadee
    const ataque = estado.ojo.objetivo > estado.ojo.nivel ? 18 : 3.2;
    const suavizado = 1 - Math.exp(-ataque * dt);
    estado.ojo.nivel += (estado.ojo.objetivo - estado.ojo.nivel) * suavizado;
    const nivel = Math.max(0, Math.min(1, estado.ojo.nivel));

    const ritmo = pensando ? 4.6 : hablando ? 2.6 : escuchando ? 2.0 : 1.3;
    const pulso = 0.5 + 0.5 * Math.sin(t * ritmo);
    const brillo = Math.min(
      1.3,
      (pensando ? 0.7 : 0.58) + 0.32 * pulso + nivel * (hablando ? 0.42 : 0.3)
    );
    const escala = 1 + 0.012 * pulso + nivel * (hablando ? 0.03 : 0.02);

    // halo
    const halo = ctx.createRadialGradient(cx, cy, R * 0.3, cx, cy, R);
    halo.addColorStop(0, "rgba(255,176,0," + (0.09 + 0.11 * brillo) + ")");
    halo.addColorStop(0.62, "rgba(255,150,0," + 0.05 * brillo + ")");
    halo.addColorStop(1, "rgba(255,150,0,0)");
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.arc(cx, cy, R, 0, Math.PI * 2);
    ctx.fill();

    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(escala, escala);

    // bisel exterior
    const bisel = ctx.createRadialGradient(
      -R * 0.26,
      -R * 0.3,
      R * 0.08,
      0,
      0,
      R * 0.96
    );
    bisel.addColorStop(0, "#30343b");
    bisel.addColorStop(0.55, "#15171b");
    bisel.addColorStop(1, "#060708");
    ctx.fillStyle = bisel;
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.94, 0, Math.PI * 2);
    ctx.fill();

    ctx.lineWidth = Math.max(1, R * 0.006);
    ctx.strokeStyle = "rgba(255,255,255,0.10)";
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.94, 0, Math.PI * 2);
    ctx.stroke();

    // arco de escucha
    if (escuchando) {
      const giro = t * 0.85;
      ctx.lineCap = "round";
      for (const [desfase, largo] of [
        [0, 0.3],
        [Math.PI, 0.16],
      ]) {
        ctx.strokeStyle = "rgba(226,232,240," + (0.16 + 0.34 * nivel) + ")";
        ctx.lineWidth = R * 0.007;
        ctx.beginPath();
        ctx.arc(
          0,
          0,
          R * 0.895,
          giro + desfase,
          giro + desfase + Math.PI * largo
        );
        ctx.stroke();
      }
      ctx.lineCap = "butt";
    }

    // marcas del aro
    const marcas = 72;
    const giroMarcas = escuchando ? t * 0.16 : 0;
    for (let i = 0; i < marcas; i++) {
      const angulo =
        (i / marcas) * Math.PI * 2 - Math.PI / 2 + giroMarcas;
      const largo = i % 6 === 0 ? R * 0.055 : R * 0.026;
      const r1 = R * 0.855;
      const r2 = r1 - largo;
      const onda = 0.5 + 0.5 * Math.sin(t * 1.5 + i * 0.34);
      const alfa =
        (i % 6 === 0 ? 0.3 : 0.12) +
        0.22 * onda * Math.min(1, brillo) +
        (escuchando ? 0.14 * nivel : 0);
      ctx.strokeStyle = "rgba(255,190,80," + alfa + ")";
      ctx.lineWidth = i % 6 === 0 ? R * 0.008 : R * 0.004;
      ctx.beginPath();
      ctx.moveTo(Math.cos(angulo) * r1, Math.sin(angulo) * r1);
      ctx.lineTo(Math.cos(angulo) * r2, Math.sin(angulo) * r2);
      ctx.stroke();
    }

    // aro interior
    ctx.fillStyle = "#050608";
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.815, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "rgba(255,176,0,0.13)";
    ctx.lineWidth = R * 0.008;
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.815, 0, Math.PI * 2);
    ctx.stroke();

    // lente
    const lente = ctx.createRadialGradient(
      -R * 0.12,
      -R * 0.15,
      R * 0.04,
      0,
      0,
      R * 0.77
    );
    lente.addColorStop(0, "#2c1d08");
    lente.addColorStop(0.55, "#150d04");
    lente.addColorStop(1, "#040405");
    ctx.fillStyle = lente;
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.77, 0, Math.PI * 2);
    ctx.fill();

    // barrido de la lente
    ctx.save();
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.77, 0, Math.PI * 2);
    ctx.clip();
    const barridoY =
      Math.sin(t * (pensando ? 1.1 : hablando ? 0.8 : 0.55)) * R * 0.72;
    const barrido = ctx.createLinearGradient(
      0,
      barridoY - R * 0.18,
      0,
      barridoY + R * 0.18
    );
    barrido.addColorStop(0, "rgba(255,200,90,0)");
    barrido.addColorStop(0.5, "rgba(255,200,90," + 0.05 * brillo + ")");
    barrido.addColorStop(1, "rgba(255,200,90,0)");
    ctx.fillStyle = barrido;
    ctx.fillRect(-R, barridoY - R * 0.18, R * 2, R * 0.36);
    ctx.restore();

    // ondas de voz: anillos que salen del iris mientras HAL habla
    if (hablando && nivel > 0.02) {
      ctx.save();
      ctx.beginPath();
      ctx.arc(0, 0, R * 0.77, 0, Math.PI * 2);
      ctx.clip();
      for (let i = 0; i < 2; i++) {
        const avance = (t * 0.62 + i * 0.5) % 1;
        ctx.strokeStyle =
          "rgba(255,198,96," + (1 - avance) * 0.22 * nivel + ")";
        ctx.lineWidth = R * 0.005;
        ctx.beginPath();
        ctx.arc(0, 0, R * (0.52 + avance * 0.24), 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.restore();
    }

    // iris
    const sacudidaX = hablando
      ? (Math.sin(t * 8.1) + Math.sin(t * 13.7)) * R * 0.004 * (0.3 + nivel)
      : 0;
    const sacudidaY = hablando
      ? Math.sin(t * 10.3) * R * 0.003 * (0.3 + nivel)
      : 0;
    ctx.save();
    ctx.translate(sacudidaX, sacudidaY);

    const irisR = R * (0.5 + 0.015 * nivel);
    const haloIris = ctx.createRadialGradient(
      0,
      0,
      R * 0.34,
      0,
      0,
      R * 0.68
    );
    haloIris.addColorStop(0, "rgba(255,150,0," + 0.18 * brillo + ")");
    haloIris.addColorStop(0.65, "rgba(255,120,0," + 0.07 * brillo + ")");
    haloIris.addColorStop(1, "rgba(255,120,0,0)");
    ctx.fillStyle = haloIris;
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.68, 0, Math.PI * 2);
    ctx.fill();

    const iris = ctx.createRadialGradient(
      -R * 0.04,
      -R * 0.05,
      R * 0.015,
      0,
      0,
      irisR
    );
    iris.addColorStop(0, "rgba(255,252,235," + 0.98 * brillo + ")");
    iris.addColorStop(0.14, "rgba(255,236,180," + 0.98 * brillo + ")");
    iris.addColorStop(0.3, "rgba(255,200,80," + 0.95 * brillo + ")");
    iris.addColorStop(0.52, "rgba(255,160,0," + 0.85 * brillo + ")");
    iris.addColorStop(0.74, "rgba(190,100,0," + 0.55 * brillo + ")");
    iris.addColorStop(0.9, "rgba(90,45,0," + 0.35 * brillo + ")");
    iris.addColorStop(1, "rgba(40,20,0,0)");
    ctx.fillStyle = iris;
    ctx.beginPath();
    ctx.arc(0, 0, irisR, 0, Math.PI * 2);
    ctx.fill();

    // separación entre iris y lente
    ctx.strokeStyle = "rgba(0,0,0,0.5)";
    ctx.lineWidth = R * 0.014;
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.515, 0, Math.PI * 2);
    ctx.stroke();

    // anillos del iris
    const anillos = [
      [0.44, 0.34, 0.006],
      [0.35, 0.28, 0.004],
      [0.26, 0.22, 0.003],
    ];
    for (const [fraccion, alfa, grosor] of anillos) {
      ctx.strokeStyle = "rgba(255,214,120," + alfa * brillo + ")";
      ctx.lineWidth = R * grosor;
      ctx.beginPath();
      ctx.arc(0, 0, R * fraccion, 0, Math.PI * 2);
      ctx.stroke();
    }

    // recubrimientos tenues de la lente
    for (const [fraccion, alfa] of [
      [0.58, 0.05],
      [0.64, 0.035],
      [0.7, 0.025],
    ]) {
      ctx.strokeStyle = "rgba(255,200,100," + alfa * brillo + ")";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(0, 0, R * fraccion, 0, Math.PI * 2);
      ctx.stroke();
    }

    // núcleo
    const nucleoR =
      R *
      (0.15 + 0.055 * nivel) *
      (1 + 0.04 * Math.sin(t * (pensando ? 5.2 : 2.2)));
    const nucleo = ctx.createRadialGradient(
      -R * 0.03,
      -R * 0.03,
      0,
      0,
      0,
      nucleoR
    );
    nucleo.addColorStop(0, "#fffdf2");
    nucleo.addColorStop(0.35, "#fff1b8");
    nucleo.addColorStop(0.7, "#ffc93c");
    nucleo.addColorStop(1, "rgba(255,160,0,0)");
    ctx.fillStyle = nucleo;
    ctx.beginPath();
    ctx.arc(0, 0, nucleoR, 0, Math.PI * 2);
    ctx.fill();

    // brillo especular
    ctx.fillStyle = "rgba(255,255,255,0.15)";
    ctx.beginPath();
    ctx.ellipse(
      -R * 0.22,
      -R * 0.26,
      R * 0.1,
      R * 0.052,
      -0.5,
      0,
      Math.PI * 2
    );
    ctx.fill();

    ctx.restore();

    // arco giratorio cuando piensa
    if (pensando) {
      const inicio = (t * 2.1) % (Math.PI * 2);
      ctx.strokeStyle = "rgba(255,224,150,0.85)";
      ctx.lineWidth = R * 0.012;
      ctx.shadowColor = "rgba(255,176,0,0.9)";
      ctx.shadowBlur = R * 0.1;
      ctx.beginPath();
      ctx.arc(0, 0, R * 0.665, inicio, inicio + Math.PI * 0.55);
      ctx.stroke();
      ctx.shadowBlur = 0;
    }

    ctx.restore();
  }

  // ------------------------------------------------------------------ ondas

  const ondas = {
    micro: {
      canvas: $("#onda-micro"),
      ctx: $("#onda-micro").getContext("2d"),
      datos: null,
      ultima: 0,
      energia: 0,
      color: "214,219,226",
      etiqueta: "micro-estado",
    },
    hal: {
      canvas: $("#onda-hal"),
      ctx: $("#onda-hal").getContext("2d"),
      datos: null,
      ultima: 0,
      energia: 0,
      color: "255,176,0",
      etiqueta: "hal-estado",
    },
  };

  function ponerValor(id, texto, activo) {
    const el = document.getElementById(id);
    if (!el) return;
    if (el.textContent !== texto) el.textContent = texto;
    el.classList.toggle("activo", !!activo);
  }

  function energia(datos) {
    if (!datos || !datos.length) return 0;
    let suma = 0;
    for (let i = 0; i < datos.length; i++) suma += datos[i] * datos[i];
    return Math.sqrt(suma / datos.length);
  }

  function actualizarNivelOjo() {
    const micro = ondas.micro.energia;
    const hal = ondas.hal.energia;
    estado.ojo.objetivo = Math.min(1, Math.max(micro, hal) * 1.5);

    // histéresis: entrar en «escuchando» pide dos mensajes altos y salir dos bajos
    if (micro > 0.16) {
      estado.ojo.microAlto = Math.min(3, estado.ojo.microAlto + 1);
    } else if (micro < 0.08) {
      estado.ojo.microAlto = Math.max(0, estado.ojo.microAlto - 1);
    }
    const reciente = performance.now() - estado.ojo.finVoz < 400;
    estado.ojo.escuchando =
      estado.ojo.microAlto >= 2 && !estado.ojo.hablando && !reciente;

    ponerValor(
      "micro-estado",
      estado.ojo.escuchando ? "escuchando" : "en espera",
      estado.ojo.escuchando
    );
    ponerValor(
      "hal-estado",
      estado.ojo.hablando ? "hablando" : "en espera",
      estado.ojo.hablando
    );
  }

  function recibirOndas(datos) {
    const ahora = performance.now();

    if (Array.isArray(datos.micro)) {
      ondas.micro.datos = datos.micro;
      ondas.micro.ultima = ahora;
      ondas.micro.energia = energia(datos.micro);
    }

    if (Array.isArray(datos.hal)) {
      ondas.hal.datos = datos.hal;
      ondas.hal.ultima = ahora;
      ondas.hal.energia = energia(datos.hal);
      // mientras llegue audio (aunque sea un fragmento flojo) HAL está hablando
      const hablando = datos.hal.length > 0;
      if (!hablando && estado.ojo.hablando) estado.ojo.finVoz = ahora;
      estado.ojo.hablando = hablando;
    }

    actualizarNivelOjo();
  }

  function ajustarOnda(onda) {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const ancho = onda.canvas.clientWidth;
    const alto = onda.canvas.clientHeight;
    if (!ancho || !alto) return null;
    const px = Math.round(ancho * dpr);
    const py = Math.round(alto * dpr);
    if (onda.canvas.width !== px || onda.canvas.height !== py) {
      onda.canvas.width = px;
      onda.canvas.height = py;
    }
    return { ancho, alto, dpr };
  }

  function dibujarOnda(onda, ms) {
    const medida = ajustarOnda(onda);
    if (!medida) return;

    const { ancho, alto, dpr } = medida;
    const ctx = onda.ctx;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, ancho, alto);

    // rejilla
    ctx.strokeStyle = "rgba(255,255,255,0.045)";
    ctx.lineWidth = 1;
    for (const fraccion of [0.25, 0.5, 0.75]) {
      const y = Math.round(alto * fraccion) + 0.5;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(ancho, y);
      ctx.stroke();
    }

    if (onda.datos && ms - onda.ultima > 700) {
      onda.datos = null;
      onda.energia = 0;
      if (onda === ondas.micro) {
        estado.ojo.microAlto = 0;
      } else {
        if (estado.ojo.hablando) estado.ojo.finVoz = performance.now();
        estado.ojo.hablando = false;
      }
      actualizarNivelOjo();
    }

    const t = ms / 1000;
    ctx.beginPath();
    if (!onda.datos || onda.datos.length < 2) {
      const y = alto / 2 + Math.sin(t * 0.8) * 0.7;
      ctx.moveTo(0, y);
      for (let x = 2; x <= ancho; x += 2) {
        ctx.lineTo(x, y + Math.sin(x * 0.02 + t * 0.7) * 0.55);
      }
    } else {
      const n = onda.datos.length;
      for (let i = 0; i < n; i++) {
        const x = (i / (n - 1)) * ancho;
        const valor = Math.max(-1, Math.min(1, onda.datos[i]));
        const y = alto / 2 - valor * alto * 0.42;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
    }

    ctx.strokeStyle = "rgba(" + onda.color + ",0.9)";
    ctx.lineWidth = 1.6;
    ctx.shadowColor = "rgba(" + onda.color + ",0.55)";
    ctx.shadowBlur = 9;
    ctx.stroke();
    ctx.shadowBlur = 0;
  }

  // ---------------------------------------------------------------- animación

  function animar(ms) {
    dibujarOjo(ms);
    dibujarOnda(ondas.micro, ms);
    dibujarOnda(ondas.hal, ms);
    requestAnimationFrame(animar);
  }

  // ------------------------------------------------------------------ arranque

  actualizarConexion(false);
  conectar();
  campo.focus();
  requestAnimationFrame(animar);
})();
