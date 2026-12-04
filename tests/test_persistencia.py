"""Base de datos: esquema, exactitud de los importes, integridad y persistencia entre reinicios."""
from decimal import Decimal

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import main


def _hoja_vacia(sesion, hoja_id=1):
    ahora = main._ahora()
    sesion.add(main.HojaDB(id=hoja_id, usuario_id=1, nombre="H", version=1, creada_en=ahora, actualizada_en=ahora))
    sesion.flush()
    


def _cliente_para(url):
    """Simula un arranque del servidor: motor nuevo sobre el mismo archivo."""
    motor = main.crear_motor(url)
    main.Base.metadata.create_all(motor)
    with motor.begin() as c:
     c.exec_driver_sql("INSERT OR IGNORE INTO usuario (id, email, password_hash, rol, activo, creado_en) VALUES (1, 'pruebas@example.com', '!', 'alumno', 1, '2026-01-01 00:00:00')")
    Sesion = sessionmaker(bind=motor)

    def _get_session():
        with Sesion() as sesion:
            yield sesion

    main.app.dependency_overrides[main.get_session] = _get_session
    return TestClient(main.app), motor


def test_esquema_tiene_las_tres_tablas_y_monto_es_numeric_14_2(motor):
    insp = inspect(motor)
    assert {"hoja", "asiento", "linea"} <= set(insp.get_table_names())

    tipo = {c["name"]: c["type"] for c in insp.get_columns("linea")}["monto"]
    assert isinstance(tipo, sa.Numeric)
    assert (tipo.precision, tipo.scale) == (14, 2)


def test_claves_foraneas_activadas_en_cada_conexion(motor):
    with motor.connect() as conexion:
        assert conexion.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


def test_importes_exactos_ida_y_vuelta(Sesion):
    valores = [
        Decimal(v)
        for v in ("0.00", "0.01", "0.10", "0.30", "1234.56", "8000.00", "999999999999.99")
    ]
    with Sesion() as s:
        _hoja_vacia(s)
        s.add(
            main.AsientoDB(
                hoja_id=1,
                num=1,
                posicion=0,
                fecha="",
                concepto="",
                lineas=[
                    main.LineaDB(lado="D", posicion=i, cuenta="1", monto=v)
                    for i, v in enumerate(valores)
                ],
            )
        )
        s.commit()

    with Sesion() as s:
        leidos = [l.monto for l in s.scalars(select(main.LineaDB).order_by(main.LineaDB.posicion))]

    assert leidos == valores
    assert all(isinstance(x, Decimal) for x in leidos)


def test_la_suma_en_python_con_decimal_es_exacta(Sesion):
    # 1000 líneas de 0,10 €: sumarlas debe dar exactamente 100,00 €
    with Sesion() as s:
        _hoja_vacia(s)
        s.add(
            main.AsientoDB(
                hoja_id=1,
                num=1,
                posicion=0,
                fecha="",
                concepto="",
                lineas=[
                    main.LineaDB(lado="D", posicion=i, cuenta="1", monto=Decimal("0.10"))
                    for i in range(1000)
                ],
            )
        )
        s.commit()

    with Sesion() as s:
        total = sum((l.monto for l in s.scalars(select(main.LineaDB))), Decimal("0"))

    assert total == Decimal("100.00")


def test_la_base_de_datos_rechaza_importes_negativos(Sesion):
    with Sesion() as s:
        _hoja_vacia(s)
        s.add(
            main.AsientoDB(
                hoja_id=1,
                num=1,
                posicion=0,
                fecha="",
                concepto="",
                lineas=[main.LineaDB(lado="D", posicion=0, cuenta="1", monto=Decimal("-1.00"))],
            )
        )
        with pytest.raises(IntegrityError):
            s.commit()


def test_la_base_de_datos_rechaza_lado_invalido(Sesion):
    with Sesion() as s:
        _hoja_vacia(s)
        s.add(
            main.AsientoDB(
                hoja_id=1,
                num=1,
                posicion=0,
                fecha="",
                concepto="",
                lineas=[main.LineaDB(lado="X", posicion=0, cuenta="1", monto=Decimal("1.00"))],
            )
        )
        with pytest.raises(IntegrityError):
            s.commit()


def test_no_se_puede_repetir_el_id_de_asiento_dentro_de_una_hoja(Sesion):
    with Sesion() as s:
        _hoja_vacia(s)
        s.add(main.AsientoDB(hoja_id=1, num=1, posicion=0, fecha="", concepto=""))
        s.add(main.AsientoDB(hoja_id=1, num=1, posicion=1, fecha="", concepto=""))
        with pytest.raises(IntegrityError):
            s.commit()


def test_los_datos_sobreviven_al_reinicio_del_servidor(db_url, crear_hoja, crear_asiento):
    c1, m1 = _cliente_para(db_url)
    r = c1.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [crear_asiento(concepto="persistente")]))
    assert r.status_code == 200
    m1.dispose()

    c2, m2 = _cliente_para(db_url)  # "arranque nuevo": otra conexión, mismo archivo
    try:
        estado = c2.get("/estado").json()
    finally:
        m2.dispose()

    assert [h["id"] for h in estado["hojas"]] == [1]
    assert estado["hojas"][0]["asientos"][0]["concepto"] == "persistente"