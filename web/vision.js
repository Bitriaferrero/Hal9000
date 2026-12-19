/* HAL9000 · visión: cámara integrada del portátil
   Panel inferior de la columna izquierda. Se carga después de app.js. */

(() => {
  "use strict";

  const caja = document.getElementById("vision");
  const video = document.getElementById("vision-video");
  const canvas = document.getElementById("vision-canvas");
  const boton = document.getElementById("vision-boton");
  const textoBoton = document.getElementById("vision-texto");
  const etiqueta = document.getElementById("vision-estado");
  const aviso = document.getElementById("vision-aviso");
  const hud = document.getElementById("vision-hud");
  const datos = document.getElementById("vision-datos");

  if (!caja || !video || !boton) return;

  const estado = {
    activa: false,
    flujo: null,
    ocupada: false,
    ancho: 0,
    alto: 0,
  };

  const RESTRICCIONES = {
    audio: false,
    video: {
      width: { ideal: 1280 },
      height: { ideal: 720 },
      frameRate: { ideal: 30, max: 30 },
      facingMode: "user",
    },
  };

  function pintar() {
    caja.dataset.estado = estado.activa ? "encendida" : "apagada";
    boton.setAttribute("aria-checked", estado.activa ? "true" : "false");
    textoBoton.textContent = "Visión";
    etiqueta.textContent = estado.activa
      ? estado.ancho
        ? estado.ancho + " × " + estado.alto
        : "encendida"
      : "apagada";
    hud.hidden = !estado.activa;
    if (estado.activa) {
      aviso.textContent = "Abriendo la cámara…";
    } else {
      aviso.textContent = "Visión desactivada";
    }
    datos.textContent = estado.ancho ? estado.ancho + "×" + estado.alto : "—";
  }

  function avisar(texto) {
    const el = document.getElementById("aviso");
    if (!el) return;
    el.textContent = texto;
    clearTimeout(avisar.t);
    avisar.t = setTimeout(() => {
      el.textContent = "";
    }, 4200);
  }

  function avisarBackend(activo) {
    if (typeof window.HAL_enviar === "function") {
      window.HAL_enviar({ tipo: "vision", activo });
    }
  }

  function medir() {
    if (!video.videoWidth) return;
    estado.ancho = video.videoWidth;
    estado.alto = video.videoHeight;
    pintar();
  }

  async function encender() {
    if (estado.activa || estado.ocupada) return;
    estado.ocupada = true;
    aviso.textContent = "Pidiendo permiso a la cámara…";

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      estado.ocupada = false;
      aviso.textContent = "Este navegador no da acceso a la cámara";
      avisar("sin acceso a la cámara");
      return;
    }

    try {
      const flujo = await navigator.mediaDevices.getUserMedia(RESTRICCIONES);
      estado.flujo = flujo;
      video.srcObject = flujo;
      await video.play().catch(() => {});

      const pista = flujo.getVideoTracks()[0];
      if (pista) {
        pista.addEventListener("ended", () => {
          apagar(false);
          avisar("la cámara se ha desconectado");
        });
      }

      estado.activa = true;
      estado.ocupada = false;
      medir();
      pintar();
      avisarBackend(true);
      avisar("visión activada");
    } catch (error) {
      estado.ocupada = false;
      estado.activa = false;
      pintar();
      const motivo =
        error && error.name === "NotAllowedError"
          ? "permiso de cámara denegado"
          : error && error.name === "NotFoundError"
            ? "no encuentro ninguna cámara"
            : error && error.name === "NotReadableError"
              ? "la cámara está ocupada por otro programa"
              : "no se pudo abrir la cámara";
      aviso.textContent = motivo;
      avisar(motivo);
    }
  }

  function apagar(comunicar = true) {
    if (estado.flujo) {
      estado.flujo.getTracks().forEach((pista) => {
        try {
          pista.stop();
        } catch {
          /* nada */
        }
      });
    }
    estado.flujo = null;
    video.srcObject = null;
    estado.activa = false;
    estado.ancho = 0;
    estado.alto = 0;
    pintar();
    if (comunicar) {
      avisarBackend(false);
      avisar("visión desactivada");
    }
  }

  boton.addEventListener("click", () => {
    if (estado.activa) apagar();
    else encender();
  });

  video.addEventListener("loadedmetadata", medir);

  // fotograma actual en JPEG (data URL) o null si no hay imagen
  function foto(maximo = 768, calidad = 0.72) {
    if (!estado.activa || !video.videoWidth || video.readyState < 2) return null;

    const escala = Math.min(1, maximo / Math.max(video.videoWidth, video.videoHeight));
    const ancho = Math.round(video.videoWidth * escala);
    const alto = Math.round(video.videoHeight * escala);

    if (canvas.width !== ancho || canvas.height !== alto) {
      canvas.width = ancho;
      canvas.height = alto;
    }

    const ctx = canvas.getContext("2d");
    ctx.drawImage(video, 0, 0, ancho, alto);
    try {
      return canvas.toDataURL("image/jpeg", calidad);
    } catch {
      return null;
    }
  }

  // al cerrar la ventana se suelta la cámara
  window.addEventListener("pagehide", () => apagar(false));

  pintar();

  window.HALVision = {
    get activa() {
      return estado.activa;
    },
    encender,
    apagar,
    foto,
  };
})();
