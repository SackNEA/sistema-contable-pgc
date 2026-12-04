"""Pruebas del módulo Aprender: carga de ejercicios, privacidad de soluciones y corrección."""
import json
from pathlib import Path
import pytest
from sqlalchemy import func, select

import main


def _ruta_ejercicios_base() -> Path:
    raiz = Path(__file__).resolve().parent.parent
    for candidata in (
        raiz / "data" / "ejercicios.json",
        raiz / "ejercicios.json",
        Path("data/ejercicios.json"),
    ):
        if candidata.is_file():
            return candidata
    return raiz / "data" / "ejercicios.json"


def _datos_ejercicios_base() -> list:
    with open(_ruta_ejercicios_base(), "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def cargar_ejercicios_base(Sesion):
    """Carga los ejercicios oficiales en la base de datos de test."""
    with Sesion() as session:
        main.cargar_ejercicios(session, _ruta_ejercicios_base())


# ======================================================================================
# CARGA IDEMPOTENTE Y VALIDACIÓN DE JSON
# ======================================================================================
def test_carga_ejercicios_idempotente(Sesion):
    ruta = _ruta_ejercicios_base()
    total_esperado = len(_datos_ejercicios_base())
    with Sesion() as s1:
        n1 = main.cargar_ejercicios(s1, ruta)
        assert n1 == total_esperado
        assert s1.scalar(select(func.count()).select_from(main.EjercicioDB)) == total_esperado
        total_var1 = s1.scalar(select(func.count()).select_from(main.SolucionVarianteDB))
        total_lin1 = s1.scalar(select(func.count()).select_from(main.SolucionLineaDB))

    # Segunda carga sobre la misma base de datos: no debe duplicar nada
    with Sesion() as s2:
        n2 = main.cargar_ejercicios(s2, ruta)
        assert n2 == total_esperado
        assert s2.scalar(select(func.count()).select_from(main.EjercicioDB)) == total_esperado
        assert s2.scalar(select(func.count()).select_from(main.SolucionVarianteDB)) == total_var1
        assert s2.scalar(select(func.count()).select_from(main.SolucionLineaDB)) == total_lin1


def test_carga_json_sintaxis_invalida(tmp_path, Sesion):
    archivo_malo = tmp_path / "corrupto.json"
    archivo_malo.write_text("{ esto no es json valido ", encoding="utf-8")
    with Sesion() as s:
        with pytest.raises(ValueError) as exc:
            main.cargar_ejercicios(s, archivo_malo)
        assert "Error de sintaxis" in str(exc.value)


def test_carga_json_campo_invalido_informa_id_y_campo(tmp_path, Sesion):
    datos = [
        {
            "id": 1,
            "tema": "Compras",
            "nivel": 1,
            # Falta 'titulo'
            "enunciado": "Compra",
            "pista": "",
            "explicacion": "Exp",
            "validado_por": "",
            "soluciones": [{"variante": "A", "debe": [], "haber": []}],
        }
    ]
    archivo_malo = tmp_path / "sin_titulo.json"
    archivo_malo.write_text(json.dumps(datos), encoding="utf-8")

    with Sesion() as s:
        with pytest.raises(ValueError) as exc:
            main.cargar_ejercicios(s, archivo_malo)
        assert "id=1" in str(exc.value)
        assert "titulo" in str(exc.value)


# ======================================================================================
# GET /ejercicios y GET /ejercicios/{id} (NUNCA EXPONEN SOLUCIÓN NI EXPLICACIÓN)
# ======================================================================================
def test_get_ejercicios_nunca_contiene_soluciones_ni_explicacion(client, cargar_ejercicios_base):
    total_esperado = len(_datos_ejercicios_base())
    r = client.get("/ejercicios")
    assert r.status_code == 200
    lista = r.json()
    assert len(lista) == total_esperado

    for ej in lista:
        assert set(ej.keys()) == {"id", "tema", "nivel", "titulo"}
        assert "soluciones" not in ej
        assert "explicacion" not in ej
        assert "enunciado" not in ej


def test_get_ejercicios_filtros_tema_y_nivel(client, cargar_ejercicios_base):
    datos = _datos_ejercicios_base()
    ids_compras_esperados = [ej["id"] for ej in datos if ej.get("tema") == "Compras"]
    total_nivel_1_esperado = len([ej for ej in datos if ej.get("nivel") == 1])

    r_compras = client.get("/ejercicios?tema=Compras").json()
    assert len(r_compras) == len(ids_compras_esperados)
    assert [ej["id"] for ej in r_compras] == ids_compras_esperados
    assert all(ej["tema"] == "Compras" for ej in r_compras)

    r_nivel = client.get("/ejercicios?nivel=1").json()
    assert len(r_nivel) == total_nivel_1_esperado
    assert all(ej["nivel"] == 1 for ej in r_nivel)

    r_vacio = client.get("/ejercicios?tema=Inexistente").json()
    assert r_vacio == []


def test_get_ejercicio_detalle_nunca_contiene_solucion_ni_explicacion(client, cargar_ejercicios_base):
    r = client.get("/ejercicios/1")
    assert r.status_code == 200
    ej = r.json()
    assert set(ej.keys()) == {"id", "tema", "nivel", "titulo", "enunciado", "pista"}
    assert "soluciones" not in ej
    assert "explicacion" not in ej


def test_get_ejercicio_inexistente_da_404(client):
    assert client.get("/ejercicios/999").status_code == 404


# ======================================================================================
# CORRECCIÓN DE ASIENTOS
# ======================================================================================
def test_correccion_correcta_devuelve_true_y_explicacion(client, cargar_ejercicios_base):
    # Ejercicio 1: Compra 8000 + 472 1680 / 400 9680
    payload = {
        "lineasDebe": [
            {"cuenta": "600", "monto": 8000.0},
            {"cuenta": "472", "monto": 1680.0},
        ],
        "lineasHaber": [
            {"cuenta": "400", "monto": 9680.0},
        ],
    }
    r = client.post("/ejercicios/1/corregir", json=payload)
    assert r.status_code == 200
    data = r.json()
    assert data["correcto"] is True
    assert data["variante"] == "A"
    assert data["descuadrado"] is False
    assert data["errores"] == []
    assert data["totalDebe"] == 9680.0
    assert data["totalHaber"] == 9680.0
    assert data["explicacion"] is not None
    assert "9.680" in data["explicacion"]


def test_correccion_lineas_en_otro_orden_es_correcta(client, cargar_ejercicios_base):
    payload = {
        "lineasDebe": [
            {"cuenta": "472", "monto": 1680.0},
            {"cuenta": "600", "monto": 8000.0},
        ],
        "lineasHaber": [
            {"cuenta": "400", "monto": 9680.0},
        ],
    }
    data = client.post("/ejercicios/1/corregir", json=payload).json()
    assert data["correcto"] is True


def test_correccion_lineas_misma_cuenta_partidas_en_dos_es_correcta(client, cargar_ejercicios_base):
    payload = {
        "lineasDebe": [
            {"cuenta": "600", "monto": 5000.0},
            {"cuenta": "600", "monto": 3000.0},
            {"cuenta": "472", "monto": 1680.0},
        ],
        "lineasHaber": [
            {"cuenta": "400", "monto": 9680.0},
        ],
    }
    data = client.post("/ejercicios/1/corregir", json=payload).json()
    assert data["correcto"] is True


def test_correccion_lineas_vacias_con_cero_se_ignoran(client, cargar_ejercicios_base):
    payload = {
        "lineasDebe": [
            {"cuenta": "600", "monto": 8000.0},
            {"cuenta": "472", "monto": 1680.0},
            {"cuenta": "", "monto": 0.0},
        ],
        "lineasHaber": [
            {"cuenta": "", "monto": 0.0},
            {"cuenta": "400", "monto": 9680.0},
        ],
    }
    data = client.post("/ejercicios/1/corregir", json=payload).json()
    assert data["correcto"] is True


def test_error_importe_distinto_y_descuadrado_sin_revelar_solucion(client, cargar_ejercicios_base):
    payload = {
        "lineasDebe": [
            {"cuenta": "600", "monto": 7000.0},  # debía ser 8000
            {"cuenta": "472", "monto": 1680.0},
        ],
        "lineasHaber": [
            {"cuenta": "400", "monto": 9680.0},
        ],
    }
    data = client.post("/ejercicios/1/corregir", json=payload).json()
    assert data["correcto"] is False
    assert data["descuadrado"] is True
    assert data["explicacion"] is None

    tipos = [e["tipo"] for e in data["errores"]]
    assert "importe_distinto" in tipos
    assert "descuadrado" in tipos

    err_imp = next(e for e in data["errores"] if e["tipo"] == "importe_distinto")
    assert err_imp["cuenta"] == "600"
    assert "8000" not in err_imp["mensaje"]
    assert "8.000" not in err_imp["mensaje"]


def test_error_cuenta_falta_no_revela_codigo(client, cargar_ejercicios_base):
    # Falta la cuenta 472
    payload = {
        "lineasDebe": [{"cuenta": "600", "monto": 8000.0}],
        "lineasHaber": [{"cuenta": "400", "monto": 8000.0}],
    }
    data = client.post("/ejercicios/1/corregir", json=payload).json()
    assert data["correcto"] is False

    err_falta = next(e for e in data["errores"] if e["tipo"] == "cuenta_falta")
    assert err_falta["lado"] == "D"
    assert "Falta una cuenta en el Debe" in err_falta["mensaje"]
    assert "472" not in err_falta["mensaje"]


def test_error_cuenta_sobrante(client, cargar_ejercicios_base):
    payload = {
        "lineasDebe": [
            {"cuenta": "600", "monto": 8000.0},
            {"cuenta": "472", "monto": 1680.0},
            {"cuenta": "572", "monto": 500.0},
        ],
        "lineasHaber": [
            {"cuenta": "400", "monto": 10180.0},
        ],
    }
    data = client.post("/ejercicios/1/corregir", json=payload).json()
    assert data["correcto"] is False

    err_sob = next(e for e in data["errores"] if e["tipo"] == "cuenta_sobrante")
    assert err_sob["cuenta"] == "572"
    assert "572" in err_sob["mensaje"]


def test_error_lado_invertido(client, cargar_ejercicios_base):
    # Ejercicio 3: Debe 400 9680 / Haber 572 9680
    payload = {
        "lineasDebe": [{"cuenta": "572", "monto": 9680.0}],
        "lineasHaber": [{"cuenta": "400", "monto": 9680.0}],
    }
    data = client.post("/ejercicios/3/corregir", json=payload).json()
    assert data["correcto"] is False
    tipos = [e["tipo"] for e in data["errores"]]
    assert "lado_invertido" in tipos


def test_reconoce_segunda_variante_valida(client, Sesion, tmp_path):
    ejercicio_multivariante = [
        {
            "id": 99,
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Pago con alternativa",
            "enunciado": "Pago por banco o por caja",
            "pista": "",
            "explicacion": "Explicación multivariante",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "400", "monto": 100.0}],
                    "haber": [{"cuenta": "572", "monto": 100.0}],
                },
                {
                    "variante": "B",
                    "debe": [{"cuenta": "400", "monto": 100.0}],
                    "haber": [{"cuenta": "570", "monto": 100.0}],
                },
            ],
        }
    ]
    f = tmp_path / "multi.json"
    f.write_text(json.dumps(ejercicio_multivariante), encoding="utf-8")

    with Sesion() as s:
        main.cargar_ejercicios(s, f)

    payload_b = {
        "lineasDebe": [{"cuenta": "400", "monto": 100.0}],
        "lineasHaber": [{"cuenta": "570", "monto": 100.0}],
    }
    data = client.post("/ejercicios/99/corregir", json=payload_b).json()
    assert data["correcto"] is True
    assert data["variante"] == "B"
    assert data["errores"] == []


def test_corregir_ejercicio_inexistente_da_404(client):
    r = client.post("/ejercicios/9999/corregir", json={"lineasDebe": [], "lineasHaber": []})
    assert r.status_code == 404