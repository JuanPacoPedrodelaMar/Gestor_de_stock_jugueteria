"""
Recibo de venta en PDF: GET /api/v1/movimientos/{id}/recibo.

Cubre el contenido (se extrae el texto del PDF), que el precio sea el de la
VENTA y no el vigente, los casos sin recibo (no es venta, pendiente, legado) y
los permisos.
"""
import io

from pypdf import PdfReader

from app.models.movimiento import Movimiento

URL = "/api/v1/movimientos"


def _texto(respuesta) -> str:
    return "\n".join(pagina.extract_text() for pagina in PdfReader(io.BytesIO(respuesta.content)).pages)


def _vender(client, **extra):
    cuerpo = {"categoria_movimiento": "venta", "cantidad_movida": 2, "id_producto": 1, **extra}
    respuesta = client.post(URL, json=cuerpo)
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def test_la_venta_devuelve_nombre_y_precio_y_el_recibo_es_un_pdf(client):
    venta = _vender(client)
    assert venta["nombre_producto"] == "Producto 1"
    assert venta["precio_unitario"] == 1500.0

    respuesta = client.get(f"{URL}/{venta['id_movimiento']}/recibo")
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"] == "application/pdf"
    assert respuesta.content.startswith(b"%PDF")
    assert f"recibo-0001-{venta['id_movimiento']:08d}.pdf" in respuesta.headers["content-disposition"]
    assert respuesta.headers["cache-control"] == "no-store"


def test_el_recibo_muestra_numero_producto_cantidad_y_total(client):
    venta = _vender(client)
    texto = _texto(client.get(f"{URL}/{venta['id_movimiento']}/recibo"))
    assert f"0001-{venta['id_movimiento']:08d}" in texto
    assert "Producto 1" in texto
    assert "$ 1.500,00" in texto   # precio unitario
    assert "$ 3.000,00" in texto   # 2 x 1.500
    assert "Cliente: Consumidor final" in texto
    assert "<b>" not in texto and "</b>" not in texto  # el marcado se interpreta, no se muestra
    assert "IVA contenido (21%)" in texto
    assert "$ 520,66" in texto     # 3000 - 3000/1.21
    assert "NO ES UNA FACTURA LEGAL" in " ".join(texto.split())  # aviso fijo al pie
    assert "sin validez fiscal" in " ".join(texto.split())


def test_con_cliente_muestra_su_documento(client, clientes):
    id_cliente = clientes.alta(documento="30123456")
    venta = _vender(client, id_cliente=id_cliente)
    texto = _texto(client.get(f"{URL}/{venta['id_movimiento']}/recibo"))
    assert "30123456" in texto
    assert "Consumidor final" not in texto


def test_el_recibo_conserva_el_precio_de_la_venta_aunque_el_producto_cambie(client, productos_mock):
    venta = _vender(client)
    primero = client.get(f"{URL}/{venta['id_movimiento']}/recibo")

    # El producto sube de precio DESPUÉS: el recibo de la venta ya hecha no cambia.
    productos_mock.falso.precios[1] = 9999.0
    segundo = client.get(f"{URL}/{venta['id_movimiento']}/recibo")

    assert "$ 3.000,00" in _texto(segundo)
    assert "9.999" not in _texto(segundo)
    assert _texto(primero) == _texto(segundo)


def test_movimiento_inexistente_da_404(client):
    assert client.get(f"{URL}/999/recibo").status_code == 404


def test_solo_las_ventas_tienen_recibo(client):
    ingreso = client.post(URL, json={"categoria_movimiento": "ingreso", "cantidad_movida": 1, "id_producto": 1}).json()
    respuesta = client.get(f"{URL}/{ingreso['id_movimiento']}/recibo")
    assert respuesta.status_code == 409
    assert "Solo las ventas" in respuesta.json()["mensaje"]


def test_una_venta_pendiente_no_tiene_recibo(client, SessionLocal):
    db = SessionLocal()
    pendiente = Movimiento(categoria_movimiento="venta", cantidad_movida=1, id_producto=1, estado="pendiente")
    db.add(pendiente)
    db.commit()
    id_movimiento = pendiente.id_movimiento
    db.close()

    respuesta = client.get(f"{URL}/{id_movimiento}/recibo")
    assert respuesta.status_code == 409
    assert "pendiente" in respuesta.json()["mensaje"]


def test_una_venta_anterior_al_registro_de_precios_no_inventa_un_precio(client, SessionLocal):
    db = SessionLocal()
    vieja = Movimiento(categoria_movimiento="venta", cantidad_movida=1, id_producto=1, estado="confirmado")
    db.add(vieja)
    db.commit()
    id_movimiento = vieja.id_movimiento
    db.close()

    respuesta = client.get(f"{URL}/{id_movimiento}/recibo")
    assert respuesta.status_code == 409
    assert "anterior al registro de precios" in respuesta.json()["mensaje"]


def test_almacen_no_puede_pedir_recibos(client):
    venta = _vender(client)
    assert client.como("almacen").get(f"{URL}/{venta['id_movimiento']}/recibo").status_code == 403
    assert client.como("ventas").get(f"{URL}/{venta['id_movimiento']}/recibo").status_code == 200


def test_datos_del_comercio_configurables_por_entorno(client, monkeypatch):
    monkeypatch.setenv("EMPRESA_RAZON_SOCIAL", "Juguetes Del Norte SRL")
    monkeypatch.setenv("EMPRESA_CUIT", "30-71234567-8")
    monkeypatch.setenv("EMPRESA_PUNTO_VENTA", "7")
    monkeypatch.setenv("RECIBO_IVA_PORCENTAJE", "0")
    venta = _vender(client)
    texto = _texto(client.get(f"{URL}/{venta['id_movimiento']}/recibo"))
    assert "Juguetes Del Norte SRL" in texto and "30-71234567-8" in texto
    assert f"0007-{venta['id_movimiento']:08d}" in texto
    assert "IVA contenido" not in texto
    assert "NO ES UNA FACTURA LEGAL" in " ".join(texto.split())  # el aviso no depende de la configuración


def test_la_leyenda_extra_se_suma_al_aviso_sin_reemplazarlo(client, monkeypatch):
    monkeypatch.setenv("RECIBO_LEYENDA", "Cambios dentro de los 30 días.")
    venta = _vender(client)
    texto = " ".join(_texto(client.get(f"{URL}/{venta['id_movimiento']}/recibo")).split())
    assert "Cambios dentro de los 30 días." in texto
    assert "NO ES UNA FACTURA LEGAL" in texto
