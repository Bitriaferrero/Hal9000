/* HAL9000 · abre y cierra el configurador de gestos como panel modal
   dentro de la propia ventana de HAL, sin cambiar de página. */

(() => {
  "use strict";

  const capa = document.getElementById("gestos-capa");
  const boton = document.getElementById("gestos-config");
  const cerrar = document.getElementById("gestos-cerrar");
  const fondo = document.getElementById("gestos-fondo");

  if (!capa || !boton) return;

  let ultimoFoco = null;

  function abrir() {
    ultimoFoco = document.activeElement;
    capa.hidden = false;
    document.body.classList.add("gestos-abierto");
    if (window.HALGestos && typeof window.HALGestos.recargar === "function") {
      window.HALGestos.recargar();
    }
    if (cerrar) cerrar.focus();
  }

  function cerrarPanel() {
    if (capa.hidden) return;
    capa.hidden = true;
    document.body.classList.remove("gestos-abierto");
    if (ultimoFoco && typeof ultimoFoco.focus === "function") {
      ultimoFoco.focus();
    }
  }

  boton.addEventListener("click", abrir);
  if (cerrar) cerrar.addEventListener("click", cerrarPanel);
  if (fondo) fondo.addEventListener("click", cerrarPanel);
  document.addEventListener("keydown", (evento) => {
    if (evento.key === "Escape" && !capa.hidden) {
      evento.preventDefault();
      cerrarPanel();
    }
  });
})();
