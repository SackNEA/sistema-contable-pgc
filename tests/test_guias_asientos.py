"""Tests de las guías prácticas del PGC (``GET /aprender/guias``).

Comprueban tres cosas:

1. La API devuelve las 10 guías completas y con el esquema correcto.
2. Todos los asientos de ejemplo cuadran al céntimo (Debe == Haber).
3. El JSON de ``data/guias_asientos.json`` es válido y no tiene ids repetidos.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.config import DATA_DIR
from app.schemas.guias import GuiaAsientoOut
from app.services.guias import cargar_guias, ruta_guias_por_defecto

RUTA_GUIAS = DATA_DIR / "guias_asientos.json"

NUMERO_GUIAS_ESPERADO = 10


@pytest.fixture
def guias_endpoint(client):
    r = client.get("/aprender/guias")
    assert r.status_code == 200, r.text
    return r.json()


# ----------------------------------------------------------------------------------
# API
# ----------------------------------------------------------------------------------
def test_endpoint_guias_devuelve_las_diez_guias(guias_endpoint):
    """La API expone las 10 guías del catálogo."""
    assert isinstance(guias_endpoint, list)
    assert len(guias_endpoint) == NUMERO_GUIAS_ESPERADO


def test_endpoint_guias_no_requiere_sesion(client):
    """Las guías son material de lectura público: se pueden consultar sin sesión."""
    r = client.get("/aprender/guias")
    assert r.status_code == 200
    assert len(r.json()) == NUMERO_GUIAS_ESPERADO


def test_endpoint_guias_cumple_el_schema(guias_endpoint):
    """Cada guía devuelta valida contra el schema Pydantic de la API."""
    for payload in guias_endpoint:
        guia = GuiaAsientoOut.model_validate(payload)
        assert guia.id >= 1
        assert guia.tema.strip()
        assert guia.titulo.strip()
        assert guia.resumen.strip()
        assert guia.cuando_se_usa.strip()
        assert guia.esquema_debe
        assert guia.esquema_haber
        assert guia.ejemplo.calculos
        assert guia.errores_frecuentes
        assert guia.filtro_tema.strip()


def test_endpoint_guias_expone_el_esquema_debe_y_haber(guias_endpoint):
    """Cada cuenta del esquema trae cuenta, nombre y explicación."""
    for payload in guias_endpoint:
        for lado in ("esquema_debe", "esquema_haber"):
            for linea in payload[lado]:
                assert linea["cuenta"].strip()
                assert linea["nombre"].strip()
                assert linea["explicacion"].strip()


def test_endpoint_guias_tiene_ids_unicos(guias_endpoint):
    ids = [g["id"] for g in guias_endpoint]
    assert len(ids) == len(set(ids))


def test_endpoint_guias_cubre_los_temas_pedagogicos(guias_endpoint):
    """Las guías cubren los diez bloques temáticos solicitados."""
    temas = {g["tema"] for g in guias_endpoint}
    assert temas == {
        "Compras",
        "Ventas",
        "Cobros y pagos",
        "Devoluciones y descuentos",
        "IVA",
        "Inmovilizado",
        "Nóminas",
        "Periodificación",
        "Cierre y regularización",
    }


def test_endpoint_guias_es_de_solo_lectura(client):
    """La ruta es de lectura: no acepta escritura."""
    assert client.post("/aprender/guias", json={}).status_code == 405
    assert client.put("/aprender/guias", json={}).status_code == 405
    assert client.delete("/aprender/guias").status_code == 405


# ----------------------------------------------------------------------------------
# Cuadre de los asientos de ejemplo
# ----------------------------------------------------------------------------------
def test_todos_los_asientos_de_ejemplo_cuadran_al_centimo(guias_endpoint):
    """El Debe y el Haber de cada ejemplo suman exactamente lo mismo."""
    for payload in guias_endpoint:
        asiento = payload["ejemplo"]["asiento"]
        total_debe = sum(
            (Decimal(str(l["monto"])) for l in asiento["debe"]), Decimal("0.00")
        )
        total_haber = sum(
            (Decimal(str(l["monto"])) for l in asiento["haber"]), Decimal("0.00")
        )
        assert total_debe == total_haber, (
            f"Guía {payload['id']} descuadrada: Debe {total_debe} != Haber {total_haber}"
        )
        assert total_debe > Decimal("0.00"), f"Guía {payload['id']} con asiento vacío"


def test_los_asientos_de_ejemplo_no_tienen_lineas_a_cero(guias_endpoint):
    """Ninguna partida tiene importe 0 ni cuenta vacía."""
    for payload in guias_endpoint:
        asiento = payload["ejemplo"]["asiento"]
        for lado in ("debe", "haber"):
            for linea in asiento[lado]:
                assert linea["cuenta"].strip()
                assert Decimal(str(linea["monto"])) > Decimal("0.00")


def test_los_importes_de_ejemplo_tienen_como_mximo_dos_decimales(guias_endpoint):
    """Todos los importes están redondeados al céntimo."""
    for payload in guias_endpoint:
        asiento = payload["ejemplo"]["asiento"]
        for lado in ("debe", "haber"):
            for linea in asiento[lado]:
                assert Decimal(str(linea["monto"])).as_tuple().exponent >= -2


# ----------------------------------------------------------------------------------
# Fichero de datos
# ----------------------------------------------------------------------------------
def test_el_fichero_de_guias_existe_y_es_json_valido():
    assert RUTA_GUIAS.is_file()
    with open(RUTA_GUIAS, "r", encoding="utf-8") as f:
        datos = json.load(f)
    assert isinstance(datos, list)
    assert len(datos) == NUMERO_GUIAS_ESPERADO


def test_el_fichero_de_guias_no_tiene_ids_repetidos():
    with open(RUTA_GUIAS, "r", encoding="utf-8") as f:
        datos = json.load(f)
    ids = [d["id"] for d in datos]
    assert len(ids) == len(set(ids))


def test_cargar_guias_valida_el_fichero_por_defecto():
    """El servicio resuelve la ruta sin depender del directorio de trabajo."""
    guias = cargar_guias(ruta_guias_por_defecto())
    assert len(guias) == NUMERO_GUIAS_ESPERADO
    assert all(isinstance(g, GuiaAsientoOut) for g in guias)


def test_cargar_guias_rechaza_un_asiento_descuadrado(tmp_path):
    """Un ejemplo descuadrado se rechaza con un error explícito."""
    with open(RUTA_GUIAS, "r", encoding="utf-8") as f:
        datos = json.load(f)
    datos[0]["ejemplo"]["asiento"]["haber"][0]["monto"] = 1.0
    roto = tmp_path / "guias_rotas.json"
    roto.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match="descuadrado"):
        cargar_guias(roto)


def test_cargar_guias_rechaza_un_fichero_inexistente(tmp_path):
    with pytest.raises(FileNotFoundError):
        cargar_guias(tmp_path / "no_existe.json")


def test_cargar_guias_rechaza_json_mal_formado(tmp_path):
    roto = tmp_path / "guias_malas.json"
    roto.write_text("{ sintaxis corrupta", encoding="utf-8")
    with pytest.raises(ValueError, match="sintaxis"):
        cargar_guias(roto)


def test_cargar_guias_rechaza_ids_repetidos(tmp_path):
    with open(RUTA_GUIAS, "r", encoding="utf-8") as f:
        datos = json.load(f)
    datos[1]["id"] = datos[0]["id"]
    roto = tmp_path / "guias_repetidas.json"
    roto.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match="id repetido"):
        cargar_guias(roto)


def test_cada_guia_apunta_a_un_tema_con_ejercicios(monkeypatch):
    """El botón 'Practicar ejercicios de este tema' debe apuntar a un tema real."""
    with open(Path(DATA_DIR) / "ejercicios.json", "r", encoding="utf-8") as f:
        ejercicios = json.load(f)
    temas = {e["tema"] for e in ejercicios}

    for guia in cargar_guias(ruta_guias_por_defecto()):
        assert guia.filtro_tema in temas, (
            f"La guía {guia.id} apunta al tema '{guia.filtro_tema}', "
            "que no existe en el catálogo de ejercicios"
        )
