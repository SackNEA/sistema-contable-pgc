"""Contrato HTTP de las hojas: lo que el frontend (cola offline) espera del servidor."""
from decimal import Decimal

from sqlalchemy import func, select

import main


def test_estado_inicial_vacio(client):
    r = client.get("/estado")
    assert r.status_code == 200
    assert r.json() == {"hojas": [], "hojaActivaId": None}


def test_crear_hoja_y_leerla_en_el_estado(client, crear_hoja, crear_asiento):
    r = client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [crear_asiento()]))
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["resultado"] == "creada"
    assert cuerpo["hoja"]["id"] == 1 and cuerpo["hoja"]["version"] == 1
    assert cuerpo["copia"] is None
    assert cuerpo["asientos"] == 1
    assert cuerpo["descuadrados"] == []

    estado = client.get("/estado").json()
    assert estado["hojaActivaId"] == 1
    hoja = estado["hojas"][0]
    assert (hoja["id"], hoja["nombre"], hoja["version"]) == (1, "Hoja 1", 1)

    asiento = hoja["asientos"][0]
    assert asiento["id"] == 1 and asiento["fecha"] == "2026-01-15"
    assert asiento["lineasDebe"] == [
        {"cuenta": "600", "monto": 8000.0},
        {"cuenta": "472", "monto": 1680.0},
    ]
    assert asiento["lineasHaber"] == [{"cuenta": "400", "monto": 9680.0}]


def test_se_conserva_el_orden_de_asientos_y_lineas(client, crear_hoja, crear_asiento):
    asientos = [
        crear_asiento(id=3, debe=[("572", 30), ("100", 20), ("430", 10)], haber=[("700", 60)]),
        crear_asiento(id=1),
        crear_asiento(id=2),
    ]
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", asientos))

    hoja = client.get("/hoja/1").json()
    assert [a["id"] for a in hoja["asientos"]] == [3, 1, 2]
    assert [l["cuenta"] for l in hoja["asientos"][0]["lineasDebe"]] == ["572", "100", "430"]


def test_los_importes_decimales_se_guardan_redondeados_a_centimos(client, crear_hoja, crear_asiento):
    asiento = crear_asiento(debe=[("572", 0.1 + 0.2), ("100", 1.005)], haber=[("700", 1.31)])
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [asiento]))

    lineas = client.get("/hoja/1").json()["asientos"][0]["lineasDebe"]
    assert Decimal(str(lineas[0]["monto"])) == Decimal("0.30")
    assert Decimal(str(lineas[1]["monto"])) == Decimal("1.01")


def test_hoja_descuadrada_se_guarda_como_borrador_e_informa(client, crear_hoja, crear_asiento):
    asiento = crear_asiento(id=7, debe=[("600", 100)], haber=[("400", 90)])
    r = client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [asiento]))

    assert r.status_code == 200
    assert r.json()["descuadrados"] == [7]
    assert len(client.get("/hoja/1").json()["asientos"]) == 1


def test_lineas_vacias_y_a_cero_se_aceptan_como_borrador(client, crear_hoja, crear_asiento):
    asiento = crear_asiento(fecha="", concepto="", debe=[("", 0)], haber=[])
    assert client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [asiento])).status_code == 200


def test_id_de_la_url_distinto_del_del_cuerpo_da_400(client, crear_hoja):
    assert client.put("/hoja/2", json=crear_hoja(1, "Hoja 1")).status_code == 400


def test_asientos_con_id_repetido_dan_400(client, crear_hoja, crear_asiento):
    payload = crear_hoja(1, "Hoja 1", [crear_asiento(id=1), crear_asiento(id=1)])
    r = client.put("/hoja/1", json=payload)
    assert r.status_code == 400
    assert "repetido" in r.json()["detail"]


def test_datos_invalidos_dan_422_y_no_guardan_nada(client, crear_hoja, crear_asiento):
    negativo = crear_asiento(debe=[("600", -5)], haber=[("400", -5)])
    assert client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [negativo])).status_code == 422
    assert client.put("/hoja/1", json=crear_hoja(1, "   ")).status_code == 422
    assert client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", version=-1)).status_code == 422
    assert client.get("/estado").json()["hojas"] == []


def test_eliminar_hoja_es_idempotente(client, crear_hoja):
    assert client.delete("/hoja/1").json() == {"eliminada": False}

    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    assert client.delete("/hoja/1").json() == {"eliminada": True}
    assert client.delete("/hoja/1").json() == {"eliminada": False}
    assert client.get("/estado").json()["hojas"] == []


def test_eliminar_hoja_borra_en_cascada_asientos_y_lineas(client, Sesion, crear_hoja, crear_asiento):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [crear_asiento(id=1), crear_asiento(id=2)]))
    client.put("/hoja/2", json=crear_hoja(2, "Hoja 2", [crear_asiento(id=1)]))

    client.delete("/hoja/1")

    with Sesion() as s:
        assert s.scalar(select(func.count()).select_from(main.AsientoDB)) == 1  # el de la hoja 2
        assert s.scalar(select(func.count()).select_from(main.LineaDB)) == 3  # sus 3 líneas
        assert s.scalar(select(func.count()).select_from(main.HojaDB)) == 1


def test_reescribir_una_hoja_no_deja_lineas_huerfanas(client, Sesion, crear_hoja, crear_asiento):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [crear_asiento(id=1), crear_asiento(id=2)]))
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [crear_asiento(id=1, concepto="nuevo")], version=1))

    with Sesion() as s:
        assert s.scalar(select(func.count()).select_from(main.AsientoDB)) == 1
        assert s.scalar(select(func.count()).select_from(main.LineaDB)) == 3


def test_la_hoja_activa_es_la_modificada_mas_recientemente(client, hoja_con):
    client.put("/hoja/1", json=hoja_con("A", id=1))
    client.put("/hoja/2", json=hoja_con("B", id=2, nombre="Hoja 2"))
    assert client.get("/estado").json()["hojaActivaId"] == 2

    client.put("/hoja/1", json=hoja_con("A editada", id=1, version=1))
    assert client.get("/estado").json()["hojaActivaId"] == 1

    client.delete("/hoja/1")
    assert client.get("/estado").json()["hojaActivaId"] == 2


def test_obtener_hoja_por_id(client, hoja_con):
    assert client.get("/hoja/9").status_code == 404

    client.put("/hoja/1", json=hoja_con("A"))
    r = client.get("/hoja/1")
    assert r.status_code == 200
    assert r.json()["asientos"][0]["concepto"] == "A"


def test_cors_permite_peticiones_desde_cualquier_origen(client):
    r = client.options(
        "/hoja/1",
        headers={
            "Origin": "http://localhost:5500",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "*"