/* HAL9000 · cambio de tema de color
   Un botón en la cabecera que va pasando por los temas y recuerda el último. */

(() => {
  "use strict";

  const TEMAS = [
    { id: "ambar", nombre: "Ámbar" },
    { id: "verde", nombre: "Verde" },
    { id: "rojo", nombre: "Rojo" },
  ];

  const CLAVE = "hal-tema";
  const boton = document.getElementById("tema");
  const nombre = document.getElementById("tema-nombre");

  function buscar(id) {
    return TEMAS.find((t) => t.id === id) || TEMAS[0];
  }

  function aplicar(id, guardar = true) {
    const tema = buscar(id);
    document.documentElement.dataset.tema = tema.id;
    if (nombre) nombre.textContent = tema.nombre;
    if (guardar) {
      try {
        localStorage.setItem(CLAVE, tema.id);
      } catch {
        /* nada */
      }
    }
  }

  function actual() {
    return buscar(document.documentElement.dataset.tema || "ambar");
  }

  function siguiente() {
    const indice = TEMAS.findIndex((t) => t.id === actual().id);
    return TEMAS[(indice + 1) % TEMAS.length];
  }

  function avisar(texto) {
    const el = document.getElementById("aviso");
    if (!el) return;
    el.textContent = texto;
    clearTimeout(avisar.t);
    avisar.t = setTimeout(() => {
      el.textContent = "";
    }, 1800);
  }

  if (boton) {
    boton.addEventListener("click", () => {
      const tema = siguiente();
      aplicar(tema.id);
      avisar("tema " + tema.nombre.toLowerCase());
    });
  }

  // estado inicial: lo que dejó el script del head, o el guardado
  let inicial = document.documentElement.dataset.tema;
  if (!inicial) {
    try {
      inicial = localStorage.getItem(CLAVE) || "ambar";
    } catch {
      inicial = "ambar";
    }
  }
  aplicar(inicial, false);

  window.HALTema = { aplicar, actual: () => actual().id, temas: TEMAS };
})();
