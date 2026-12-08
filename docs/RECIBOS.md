# Recibo de venta en PDF

Cada venta confirmada genera un **recibo en PDF** que se puede **imprimir** o **descargar** desde la pantalla de Movimientos.

## Cómo se usa

1. En **Movimientos**, registrá una venta (categoría *Venta*).
2. Cuando aparece el mensaje verde, se muestra el panel **«Recibo de la venta»** con cuatro botones:
   **Imprimir recibo**, **Descargar PDF**, **Ver en otra pestaña** y **Cerrar**.
3. Más tarde, en el **Historial**, cada venta confirmada tiene un botón **Recibo** para reimprimirlo.
   La reimpresión devuelve siempre el mismo documento.

Solo las **ventas** tienen recibo. Ingresos, estropeos y devoluciones no (una devolución requeriría una nota de crédito, que no está implementada).

## Cómo funciona

| Pieza | Dónde | Qué hace |
|---|---|---|
| Snapshot de la venta | `services/movimientos/app/models/movimiento.py` | Al confirmar, el movimiento guarda `nombre_producto` y `precio_unitario` tal como estaban en ese momento. Así el recibo no cambia si después se edita el precio. |
| Generador del PDF | `app/services/recibo_service.py` (ReportLab) | Arma el documento solo con lo guardado en el movimiento. |
| Endpoint | `GET /api/v1/movimientos/{id}/recibo` | Devuelve `application/pdf`. Roles: `admin`, `ventas`, `mixto`. |
| Frontend | `frontend/recibos.js` | Pide el PDF con la sesión (por eso no es un simple enlace), y ofrece imprimir/descargar/abrir. |

- **Número de comprobante:** `PPPP-NNNNNNNN` = punto de venta (`EMPRESA_PUNTO_VENTA`) + id del movimiento.
- **Fecha:** se muestra en hora de Argentina (America/Argentina/Buenos_Aires).
- **Cliente:** el documento del cliente si se eligió uno; si no, «Consumidor final».
- **Impresión:** el PDF se carga en un iframe invisible y se llama a `print()`. Si el navegador no lo permite, se abre en otra pestaña (Ctrl+P). Para esto, la CSP de `frontend/nginx-seguridad.conf` permite `frame-src blob:` y `object-src blob:` (solo blobs creados por el propio script).

## Configuración (datos del comercio)

Variables de entorno del servicio `movimientos` (ver `.env.example`; ya están pasadas en `docker-compose.yml` y `docker-compose.prod.yml`):

| Variable | Por defecto | Qué es |
|---|---|---|
| `EMPRESA_RAZON_SOCIAL` | `Juguetería (datos de ejemplo)` | Nombre que se imprime |
| `EMPRESA_CUIT` | `30-00000000-0` | CUIT |
| `EMPRESA_DOMICILIO` | `Domicilio del comercio` | Domicilio comercial |
| `EMPRESA_CONDICION_IVA` | `Responsable Inscripto` | Condición frente al IVA |
| `EMPRESA_INICIO_ACTIVIDADES` | *(vacío)* | Si se completa, se imprime |
| `EMPRESA_PUNTO_VENTA` | `1` | Punto de venta del número de comprobante |
| `RECIBO_IVA_PORCENTAJE` | `21` | IVA contenido que se discrimina en el total; `0` oculta la línea |
| `RECIBO_LEYENDA` | *(vacío)* | Línea extra opcional al pie. El aviso de «no es factura legal» sale siempre |

**Los valores por defecto son de ejemplo.** Hay que completarlos con los datos reales antes de entregar un recibo a un cliente.

## Qué NO cubre (leer antes de presentar)

Este recibo es un **comprobante de la operación generado por el sistema**. **No es una factura ni un ticket fiscal.** En Argentina, la factura/ticket electrónico válido se emite con **CAE** a través de los servicios de ARCA (ex AFIP), con su numeración y datos fiscales propios. Eso requiere inscripción, certificado digital y la integración con los web services de ARCA (WSFE), y está **fuera del alcance** de este proyecto.

Por eso el PDF lleva **siempre**, al pie y dentro de un recuadro, el aviso *«ESTE DOCUMENTO NO ES UNA FACTURA LEGAL. Es un comprobante interno de la operación, sin validez fiscal.»* No se puede quitar por configuración. Si el profesor pide una factura electrónica real, el camino es integrar ARCA (por ejemplo, un servicio nuevo que obtenga el CAE y lo imprima en el comprobante).

Qué requisitos legales exactos corresponden al comercio (tipo de comprobante, discriminación de IVA, Ley 27.743 de transparencia fiscal, etc.) depende de su condición fiscal: conviene confirmarlo con un contador o con la normativa vigente de ARCA. Esto no es asesoramiento legal.

## Limitaciones conocidas

- Una venta es **un producto por movimiento**, así que cada recibo tiene una sola línea de detalle.
- Las ventas **anteriores a esta función** no tienen precio guardado: devuelven `409` en vez de inventar un importe.
- Si una venta queda `pendiente` y la confirma la **reconciliación** (admin), el precio guardado es el vigente al reconciliar, porque el de la venta original no se conservó.
- La numeración usa el id del movimiento: es única y creciente, pero puede tener saltos (por ejemplo, intentos de venta descartados por falta de stock). Una numeración fiscal correlativa sin saltos la da ARCA.

## Tests

- `services/movimientos/tests/test_recibo.py`: contenido del PDF (se extrae su texto), precio congelado, casos sin recibo, permisos y configuración por entorno.
- `services/movimientos/tests/test_migraciones.py`: la migración agrega las columnas a bases existentes.
