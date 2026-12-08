"""
Recibo de venta en PDF.

Genera el comprobante que se entrega al cliente cuando se confirma una venta.
Se arma SIEMPRE a partir de lo que quedó guardado en el movimiento (nombre y
precio del producto al momento de la venta, ver models/movimiento.py), nunca
consultando el precio vigente: así el recibo de una venta no cambia aunque el
producto se edite después, y volver a pedirlo devuelve el mismo documento.

Datos del comercio (razón social, CUIT, domicilio, condición frente al IVA,
punto de venta): se configuran con variables de entorno EMPRESA_* (ver
.env.example). Los valores por defecto son de EJEMPLO y están pensados para
desarrollo; en un uso real hay que completarlos.

IMPORTANTE: este documento es un recibo/comprobante interno. NO reemplaza a la
factura o ticket electrónico con CAE que ARCA exige emitir a través de sus
servicios (ver docs/RECIBOS.md). Por eso SIEMPRE lleva, abajo, el aviso
AVISO_NO_FACTURA (no se puede quitar por configuración). RECIBO_LEYENDA agrega,
si se define, una línea extra debajo.
"""
import io
import os
from datetime import timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from app.models.movimiento import ESTADO_CONFIRMADO, Movimiento

ZONA_HORARIA = ZoneInfo("America/Argentina/Buenos_Aires")
CENTAVOS = Decimal("0.01")

AVISO_NO_FACTURA = (
    "ESTE DOCUMENTO NO ES UNA FACTURA LEGAL. Es un comprobante interno de la operación, "
    "sin validez fiscal."
)


class ReciboNoDisponible(Exception):
    """El movimiento existe pero no admite recibo (no es una venta confirmada, o es anterior a esta función)."""


def _empresa() -> dict:
    """Datos del comercio, leídos en cada recibo para que un cambio de entorno se note sin tocar código."""
    return {
        "nombre": os.getenv("EMPRESA_RAZON_SOCIAL", "Juguetería (datos de ejemplo)"),
        "cuit": os.getenv("EMPRESA_CUIT", "30-00000000-0"),
        "domicilio": os.getenv("EMPRESA_DOMICILIO", "Domicilio del comercio"),
        "condicion_iva": os.getenv("EMPRESA_CONDICION_IVA", "Responsable Inscripto"),
        "inicio_actividades": os.getenv("EMPRESA_INICIO_ACTIVIDADES", ""),
        "punto_venta": int(os.getenv("EMPRESA_PUNTO_VENTA", "1")),
        # Alícuota de IVA contenido en el precio (consumidor final). 0 = no se muestra la línea.
        "iva_porcentaje": Decimal(os.getenv("RECIBO_IVA_PORCENTAJE", "21")),
        "leyenda": os.getenv("RECIBO_LEYENDA", ""),  # línea extra opcional; el aviso de no-factura va siempre
    }


def numero_de_recibo(movimiento: Movimiento, punto_venta: Optional[int] = None) -> str:
    """'0001-00000042': punto de venta + número correlativo (el id del movimiento)."""
    if punto_venta is None:
        punto_venta = _empresa()["punto_venta"]
    return f"{punto_venta:04d}-{movimiento.id_movimiento:08d}"


def validar_recibo(movimiento: Movimiento) -> None:
    """Levanta ReciboNoDisponible con el motivo si el movimiento no admite recibo."""
    if movimiento.categoria_movimiento != "venta":
        raise ReciboNoDisponible("Solo las ventas tienen recibo.")
    if movimiento.estado != ESTADO_CONFIRMADO:
        raise ReciboNoDisponible(
            "La venta todavía está pendiente de confirmación: el recibo se emite cuando se confirma."
        )
    if movimiento.precio_unitario is None or not movimiento.nombre_producto:
        raise ReciboNoDisponible(
            "Esta venta es anterior al registro de precios, por lo que no se puede emitir un recibo fiel."
        )


def _dinero(valor: Decimal) -> str:
    """Formato argentino: $ 1.234,50"""
    texto = f"{valor.quantize(CENTAVOS, rounding=ROUND_HALF_UP):,.2f}"
    return "$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _fecha_local(movimiento: Movimiento) -> str:
    fecha = movimiento.fecha_hora
    if fecha.tzinfo is None:  # SQLite devuelve la fecha sin zona; CURRENT_TIMESTAMP es UTC
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha.astimezone(ZONA_HORARIA).strftime("%d/%m/%Y %H:%M")


def generar_recibo_pdf(movimiento: Movimiento) -> bytes:
    """Devuelve el PDF (bytes) del recibo de una venta confirmada."""
    validar_recibo(movimiento)
    empresa = _empresa()

    precio = Decimal(str(movimiento.precio_unitario)).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
    cantidad = movimiento.cantidad_movida
    total = (precio * cantidad).quantize(CENTAVOS, rounding=ROUND_HALF_UP)

    estilos = getSampleStyleSheet()
    normal = ParagraphStyle("normal", parent=estilos["Normal"], fontSize=9.5, leading=13)
    chico = ParagraphStyle("chico", parent=normal, fontSize=8, leading=10, textColor=colors.HexColor("#555555"))
    titulo = ParagraphStyle("titulo", parent=estilos["Title"], fontSize=17, leading=20, spaceAfter=2, alignment=0)
    centrado = ParagraphStyle("centrado", parent=normal, alignment=1)

    def p(texto, estilo=normal):
        return Paragraph(escape(str(texto)), estilo)

    numero = numero_de_recibo(movimiento, empresa["punto_venta"])
    cliente = (
        f"Documento {movimiento.cliente_documento}" if movimiento.cliente_documento else "Consumidor final"
    )

    contenido = []

    # Encabezado: comercio a la izquierda, datos del comprobante a la derecha.
    izquierda = [p(empresa["nombre"], titulo), p(f"CUIT: {empresa['cuit']}"), p(empresa["domicilio"]),
                 p(f"Condición frente al IVA: {empresa['condicion_iva']}")]
    if empresa["inicio_actividades"]:
        izquierda.append(p(f"Inicio de actividades: {empresa['inicio_actividades']}"))
    derecha = [p("RECIBO DE COMPRA", titulo), p(f"N° {numero}"), p(f"Fecha: {_fecha_local(movimiento)}")]
    cabecera = Table([[izquierda, derecha]], colWidths=[95 * mm, 75 * mm])
    cabecera.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.black),
        ("LINEAFTER", (0, 0), (0, 0), 0.8, colors.black),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    contenido += [cabecera, Spacer(1, 6 * mm)]

    # Paragraph interpreta marcado: la etiqueta va en negrita y el dato, escapado.
    contenido.append(Paragraph(f"<b>Cliente:</b> {escape(cliente)}", normal))
    if movimiento.dni_empleado:
        contenido.append(Paragraph(f"<b>Atendido por (DNI):</b> {escape(movimiento.dni_empleado)}", normal))
    contenido.append(Spacer(1, 5 * mm))

    # Detalle
    filas = [["Cant.", "Descripción", "Precio unit.", "Subtotal"],
             [str(cantidad), p(movimiento.nombre_producto), _dinero(precio), _dinero(total)]]
    detalle = Table(filas, colWidths=[18 * mm, 86 * mm, 33 * mm, 33 * mm], repeatRows=1)
    detalle.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("ALIGN", (0, 0), (0, -1), "CENTER"), ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    contenido += [detalle, Spacer(1, 4 * mm)]

    # Totales
    filas_total = [["TOTAL", _dinero(total)]]
    if empresa["iva_porcentaje"] > 0:
        divisor = Decimal(1) + empresa["iva_porcentaje"] / Decimal(100)
        iva = (total - total / divisor).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
        filas_total.insert(0, [f"IVA contenido ({empresa['iva_porcentaje'].normalize():f}%)", _dinero(iva)])
    totales = Table(filas_total, colWidths=[137 * mm, 33 * mm])
    totales.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"), ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("FONTSIZE", (0, -1), (-1, -1), 12),
        ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.black),
    ]))
    contenido += [totales, Spacer(1, 12 * mm)]

    contenido.append(p("¡Gracias por su compra!", centrado))
    contenido.append(Spacer(1, 6 * mm))

    # Aviso fijo, destacado y siempre presente: este recibo no reemplaza a la factura fiscal.
    aviso = Table([[Paragraph(
        f"<b>{escape(AVISO_NO_FACTURA)}</b>",
        ParagraphStyle("aviso", parent=normal, alignment=1, fontSize=10, leading=13),
    )]], colWidths=[170 * mm])
    aviso.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1.2, colors.black),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f2f2f2")),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    contenido.append(aviso)
    if empresa["leyenda"]:
        contenido += [Spacer(1, 3 * mm), p(empresa["leyenda"], ParagraphStyle("ley", parent=chico, alignment=1))]

    buffer = io.BytesIO()
    SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
        title=f"Recibo {numero}", author=empresa["nombre"],
    ).build(contenido)
    return buffer.getvalue()
