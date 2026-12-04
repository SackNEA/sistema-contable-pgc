"""Pruebas de endurecimiento del módulo Aprender: validaciones estrictas y robustez."""
import json
import logging
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import main


def test_variante_descuadrada_falla(tmp_path, Sesion):
    datos = [
        {
            "id": 10,
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Prueba descuadre",
            "enunciado": "Enunciado",
            "pista": "",
            "explicacion": "Explicación",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "600", "monto": 8000.0}],
                    "haber": [{"cuenta": "400", "monto": 7000.0}],
                }
            ],
        }
    ]
    f = tmp_path / "descuadrado.json"
    f.write_text(json.dumps(datos), encoding="utf-8")
    with Sesion() as s:
        with pytest.raises(ValueError) as exc:
            main.cargar_ejercicios(s, f)
        msg = str(exc.value)
        assert "id=10" in msg
        assert "variante 'A'" in msg
        assert "descuadrada" in msg


def test_linea_solucion_cuenta_vacia_falla(tmp_path, Sesion):
    datos = [
        {
            "id": 11,
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Cuenta vacía",
            "enunciado": "Enunciado",
            "pista": "",
            "explicacion": "Explicación",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "", "monto": 100.0}],
                    "haber": [{"cuenta": "400", "monto": 100.0}],
                }
            ],
        }
    ]
    f = tmp_path / "cuenta_vacia.json"
    f.write_text(json.dumps(datos), encoding="utf-8")
    with Sesion() as s:
        with pytest.raises(ValueError) as exc:
            main.cargar_ejercicios(s, f)
        msg = str(exc.value)
        assert "id=11" in msg
        assert "cuenta vacía" in msg


def test_linea_solucion_monto_cero_falla(tmp_path, Sesion):
    datos = [
        {
            "id": 12,
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Monto cero",
            "enunciado": "Enunciado",
            "pista": "",
            "explicacion": "Explicación",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "600", "monto": 0.0}],
                    "haber": [{"cuenta": "400", "monto": 0.0}],
                }
            ],
        }
    ]
    f = tmp_path / "monto_cero.json"
    f.write_text(json.dumps(datos), encoding="utf-8")
    with Sesion() as s:
        with pytest.raises(ValueError) as exc:
            main.cargar_ejercicios(s, f)
        msg = str(exc.value)
        assert "id=12" in msg
        assert "monto 0" in msg


def test_variantes_repetidas_en_ejercicio_falla(tmp_path, Sesion):
    datos = [
        {
            "id": 13,
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Variantes repetidas",
            "enunciado": "Enunciado",
            "pista": "",
            "explicacion": "Explicación",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "600", "monto": 100.0}],
                    "haber": [{"cuenta": "400", "monto": 100.0}],
                },
                {
                    "variante": "A",
                    "debe": [{"cuenta": "601", "monto": 100.0}],
                    "haber": [{"cuenta": "400", "monto": 100.0}],
                },
            ],
        }
    ]
    f = tmp_path / "variantes_repetidas.json"
    f.write_text(json.dumps(datos), encoding="utf-8")
    with Sesion() as s:
        with pytest.raises(ValueError) as exc:
            main.cargar_ejercicios(s, f)
        msg = str(exc.value)
        assert "id=13" in msg
        assert "variantes repetidas" in msg


def test_ids_duplicados_falla_y_no_modifica_bd(tmp_path, Sesion):
    base = [
        {
            "id": 1,
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Base",
            "enunciado": "Enunciado",
            "pista": "",
            "explicacion": "Explicación",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "600", "monto": 100.0}],
                    "haber": [{"cuenta": "400", "monto": 100.0}],
                }
            ],
        }
    ]
    f_base = tmp_path / "base.json"
    f_base.write_text(json.dumps(base), encoding="utf-8")
    with Sesion() as s:
        main.cargar_ejercicios(s, f_base)

    duplicados = [
        {
            "id": 2,
            "tema": "Ventas",
            "nivel": 1,
            "titulo": "Primero",
            "enunciado": "Enunciado",
            "pista": "",
            "explicacion": "Exp",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "430", "monto": 50.0}],
                    "haber": [{"cuenta": "700", "monto": 50.0}],
                }
            ],
        },
        {
            "id": 2,
            "tema": "Ventas",
            "nivel": 1,
            "titulo": "Segundo",
            "enunciado": "Enunciado",
            "pista": "",
            "explicacion": "Exp",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "430", "monto": 60.0}],
                    "haber": [{"cuenta": "700", "monto": 60.0}],
                }
            ],
        },
    ]
    f_dup = tmp_path / "duplicados.json"
    f_dup.write_text(json.dumps(duplicados), encoding="utf-8")

    with Sesion() as s:
        with pytest.raises(ValueError) as exc:
            main.cargar_ejercicios(s, f_dup)
        msg = str(exc.value)
        assert "id repetido" in msg
        assert "2" in msg

        ejercicios = s.scalars(select(main.EjercicioDB)).all()
        assert len(ejercicios) == 1
        assert ejercicios[0].id == 1


def test_enunciado_1001_caracteres_falla(tmp_path, Sesion):
    datos = [
        {
            "id": 14,
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Enunciado largo",
            "enunciado": "E" * 1001,
            "pista": "",
            "explicacion": "Explicación",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "600", "monto": 100.0}],
                    "haber": [{"cuenta": "400", "monto": 100.0}],
                }
            ],
        }
    ]
    f = tmp_path / "enunciado_largo.json"
    f.write_text(json.dumps(datos), encoding="utf-8")
    with Sesion() as s:
        with pytest.raises(ValueError) as exc:
            main.cargar_ejercicios(s, f)
        msg = str(exc.value)
        assert "id=14" in msg
        assert "enunciado" in msg


def test_corregir_cuenta_vacia_con_importe_da_422(client, Sesion, tmp_path):
    datos = [
        {
            "id": 20,
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Para corrección",
            "enunciado": "Enunciado",
            "pista": "",
            "explicacion": "Explicación",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "600", "monto": 100.0}],
                    "haber": [{"cuenta": "400", "monto": 100.0}],
                }
            ],
        }
    ]
    f = tmp_path / "ej.json"
    f.write_text(json.dumps(datos), encoding="utf-8")
    with Sesion() as s:
        main.cargar_ejercicios(s, f)

    payload = {
        "lineasDebe": [{"cuenta": "", "monto": 100.0}],
        "lineasHaber": [{"cuenta": "400", "monto": 100.0}],
    }
    r = client.post("/ejercicios/20/corregir", json=payload)
    assert r.status_code == 422
    assert r.json()["detail"] == "Hay una línea con importe y sin cuenta"


def test_corregir_cuenta_vacia_con_monto_cero_sigue_funcionando(client, Sesion, tmp_path):
    datos = [
        {
            "id": 21,
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Para corrección con cero",
            "enunciado": "Enunciado",
            "pista": "",
            "explicacion": "Explicación",
            "validado_por": "",
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "600", "monto": 100.0}],
                    "haber": [{"cuenta": "400", "monto": 100.0}],
                }
            ],
        }
    ]
    f = tmp_path / "ej.json"
    f.write_text(json.dumps(datos), encoding="utf-8")
    with Sesion() as s:
        main.cargar_ejercicios(s, f)

    payload = {
        "lineasDebe": [
            {"cuenta": "600", "monto": 100.0},
            {"cuenta": "", "monto": 0.0},
        ],
        "lineasHaber": [
            {"cuenta": "400", "monto": 100.0},
            {"cuenta": "", "monto": 0.0},
        ],
    }
    r = client.post("/ejercicios/21/corregir", json=payload)
    assert r.status_code == 200
    assert r.json()["correcto"] is True


def test_arranque_sin_ejercicios_json_registra_aviso(monkeypatch, caplog):
    monkeypatch.setenv("EJERCICIOS_JSON", "/ruta/inexistente/ejercicios_fantasma.json")
    with caplog.at_level(logging.WARNING, logger="classic_apunte"):
        with TestClient(main.app):
            pass
    assert any("No se encontró el archivo de ejercicios" in record.message for record in caplog.records)


def test_arranque_json_mal_formado_impide_arranque(monkeypatch, tmp_path):
    malo = tmp_path / "mal_formado.json"
    malo.write_text("{ sintaxis corrupta", encoding="utf-8")
    monkeypatch.setenv("EJERCICIOS_JSON", str(malo))
    with pytest.raises(ValueError):
        with TestClient(main.app):
            pass