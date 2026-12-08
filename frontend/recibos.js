/**
 * Recibo de venta en PDF: descargar, imprimir y volver a emitirlo.
 *
 * El PDF lo genera el servicio de Movimientos (GET /api/v1/movimientos/{id}/recibo)
 * a partir de lo guardado al momento de la venta. Acá solo se lo pide con la sesión
 * (apiFetch agrega el token: por eso no es un simple <a href>) y se ofrece:
 *
 *   - Imprimir: el PDF se carga en un iframe invisible y se llama a su print().
 *     Si el navegador no lo permite, se abre en otra pestaña para imprimir con Ctrl+P.
 *   - Descargar: se guarda el archivo.
 *   - Ver en otra pestaña.
 *
 * El panel aparece solo tras registrar una venta (lo llama movimientos.js) o al
 * tocar «Recibo» en una fila del historial (reimpresión).
 *
 * Estas funciones usan helpers de app.js y movimientos.js (mismo scope global);
 * MOVIMIENTOS_API_BASE se lee en el momento de usarse, no al cargar este archivo.
 * Los blob: que se generan acá están permitidos por la CSP (frame-src / object-src blob:).
 */
const panelRecibo = document.getElementById("panel-recibo");
const resumenRecibo = document.getElementById("recibo-resumen");
const btnReciboImprimir = document.getElementById("btn-recibo-imprimir");
const btnReciboDescargar = document.getElementById("btn-recibo-descargar");
const btnReciboAbrir = document.getElementById("btn-recibo-abrir");
const btnReciboCerrar = document.getElementById("btn-recibo-cerrar");

// Venta cuyo recibo está en el panel: { id, promesa (blob + nombre de archivo) }
let reciboActual = null;

const FORMATO_PESOS = new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS" });

/** Contenido de la columna «Recibo» del historial: solo las ventas confirmadas con precio guardado. */
function celdaRecibo(mov) {
  const tieneRecibo =
    mov.categoria_movimiento === "venta" && mov.estado !== "pendiente" && mov.precio_unitario != null;
  if (!tieneRecibo) return "—";
  return `<button type="button" class="btn-secundario btn-chico btn-recibo" data-recibo="${Number(mov.id_movimiento)}" aria-label="Ver o imprimir el recibo de la venta ${Number(mov.id_movimiento)}">🧾 Recibo</button>`;
}

/** Pide el PDF y lo devuelve como { blob, nombre }. Lanza Error con un mensaje para el usuario. */
async function descargarPdfDeRecibo(idMovimiento) {
  let resp;
  try {
    resp = await apiFetchConTimeout(`${MOVIMIENTOS_API_BASE}/movimientos/${idMovimiento}/recibo`);
  } catch (error) {
    if (error.sesionExpirada) throw error;
    throw new Error(describirFallaDeRed(error, "Probá de nuevo en unos segundos."));
  }
  if (!resp.ok) {
    const data = await leerJson(resp);
    throw new Error(data.mensaje || "No se pudo generar el recibo.");
  }
  const disposicion = resp.headers.get("Content-Disposition") || "";
  const coincide = /filename="?([\w.\-]+\.pdf)"?/i.exec(disposicion);
  const nombre = coincide ? coincide[1] : `recibo-${String(idMovimiento).padStart(8, "0")}.pdf`;
  return { blob: await resp.blob(), nombre };
}

/** El PDF del recibo actual: se pide una sola vez y se reutiliza para imprimir, descargar y abrir. */
function pdfDelReciboActual() {
  if (!reciboActual) return Promise.reject(new Error("No hay un recibo seleccionado."));
  if (!reciboActual.promesa) {
    const idPedido = reciboActual.id;
    reciboActual.promesa = descargarPdfDeRecibo(idPedido).catch((error) => {
      // Si falló, el próximo clic vuelve a intentar en vez de quedarse con el error.
      if (reciboActual && reciboActual.id === idPedido) reciboActual.promesa = null;
      throw error;
    });
  }
  return reciboActual.promesa;
}

/** Muestra el panel del recibo para una venta (la que se acaba de registrar o una del historial). */
function mostrarReciboDeVenta(mov, resumen = null) {
  if (!panelRecibo) return;
  limpiarRecibo();
  reciboActual = { id: mov.id_movimiento, promesa: null };

  if (resumen) {
    resumenRecibo.textContent = resumen;
  } else {
    const partes = [`Venta #${mov.id_movimiento} registrada.`];
    if (mov.nombre_producto && mov.precio_unitario != null) {
      const total = mov.precio_unitario * mov.cantidad_movida;
      partes.push(`${mov.cantidad_movida} × ${mov.nombre_producto} — total ${FORMATO_PESOS.format(total)}.`);
    }
    partes.push("El recibo en PDF está listo: podés imprimirlo o guardarlo.");
    resumenRecibo.textContent = partes.join(" ");
  }

  panelRecibo.hidden = false;
  if (panelRecibo.scrollIntoView) panelRecibo.scrollIntoView({ block: "nearest", behavior: "smooth" });
  panelRecibo.focus({ preventScroll: true });
  // Se adelanta el pedido: al tocar Imprimir ya está descargado. Si falla, se avisa recién al usar un botón.
  pdfDelReciboActual().catch(() => {});
}

function limpiarRecibo() {
  reciboActual = null;
  if (panelRecibo) panelRecibo.hidden = true;
  if (resumenRecibo) resumenRecibo.textContent = "";
}

/** Ejecuta una acción sobre el PDF con el botón en estado de carga y los errores en el aviso global. */
async function conReciboListo(boton, textoCargando, textoFinal, accion) {
  if (boton.disabled) return;
  bloquearBoton(boton, textoCargando);
  try {
    const pdf = await pdfDelReciboActual();
    accion(pdf);
  } catch (error) {
    if (error.sesionExpirada) return;
    mostrarEstado(error.message || "No se pudo obtener el recibo.", "error");
  } finally {
    liberarBoton(boton, textoFinal);
  }
}

function abrirPdfEnPestana(pdf) {
  const url = URL.createObjectURL(pdf.blob);
  const ventana = window.open(url, "_blank");
  if (!ventana) {
    URL.revokeObjectURL(url);
    mostrarEstado("El navegador bloqueó la pestaña nueva. Permitila para este sitio o usá «Descargar PDF».", "error");
    return;
  }
  setTimeout(() => URL.revokeObjectURL(url), 5 * 60 * 1000);
}

function descargarPdf(pdf) {
  const url = URL.createObjectURL(pdf.blob);
  const enlace = document.createElement("a");
  enlace.href = url;
  enlace.download = pdf.nombre;
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

/** Imprime el PDF sin sacar al usuario de la pantalla; si el navegador no deja, lo abre en otra pestaña. */
function imprimirPdf(pdf) {
  const url = URL.createObjectURL(pdf.blob);
  const marco = document.createElement("iframe");
  marco.title = "Recibo para imprimir";
  marco.setAttribute("aria-hidden", "true");
  marco.tabIndex = -1;
  marco.style.cssText = "position:fixed;right:0;bottom:0;width:1px;height:1px;border:0;opacity:0;pointer-events:none;";

  let limpio = false;
  const limpiar = () => {
    if (limpio) return;
    limpio = true;
    marco.remove();
    URL.revokeObjectURL(url);
  };

  marco.addEventListener("load", () => {
    try {
      marco.contentWindow.addEventListener("afterprint", limpiar);
      marco.contentWindow.focus();
      marco.contentWindow.print();
    } catch (error) {
      limpiar();
      abrirPdfEnPestana(pdf);
      mostrarEstado("No se pudo imprimir directo: se abrió el recibo en otra pestaña (Ctrl+P para imprimir).", "error");
    }
  });
  marco.src = url;
  document.body.appendChild(marco);
  setTimeout(limpiar, 10 * 60 * 1000); // red de seguridad si el navegador nunca avisa el fin de la impresión
}

if (panelRecibo) {
  btnReciboImprimir.addEventListener("click", () =>
    conReciboListo(btnReciboImprimir, "Preparando...", "🖨️ Imprimir recibo", imprimirPdf));
  btnReciboDescargar.addEventListener("click", () =>
    conReciboListo(btnReciboDescargar, "Descargando...", "⬇️ Descargar PDF", descargarPdf));
  btnReciboAbrir.addEventListener("click", () =>
    conReciboListo(btnReciboAbrir, "Abriendo...", "🔎 Ver en otra pestaña", abrirPdfEnPestana));
  btnReciboCerrar.addEventListener("click", limpiarRecibo);
  panelRecibo.addEventListener("keydown", (evento) => {
    if (evento.key === "Escape") limpiarRecibo();
  });

  // Reimpresión desde el historial (delegación: las filas se vuelven a dibujar en cada carga).
  document.getElementById("tabla-movimientos").addEventListener("click", (evento) => {
    const boton = evento.target.closest("button[data-recibo]");
    if (!boton) return;
    const id = parseInt(boton.dataset.recibo, 10);
    mostrarReciboDeVenta(
      { id_movimiento: id },
      `Recibo de la venta #${id}. Se imprime tal como quedó al momento de la venta.`
    );
  });
}
