"""Pruebas del módulo de Libros Registro de IVA y Resumen Trimestral/Anual."""
from decimal import Decimal
from types import SimpleNamespace
import main


def _crear_terceros_base(client):
    r_cli = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Alfa", "cifNif": "A11111111"})
    r_pro = client.post("/terceros", json={"tipo": "proveedor", "nombre": "Proveedor Beta", "cifNif": "B22222222"})
    return r_cli.json()["tercero"]["id"], r_pro.json()["tercero"]["id"]


def _poblar_datos_t1_2026(client, cli_id, pro_id):
    # Emitidas en T1 2026
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "E1", "fecha": "2026-01-15",
        "baseImponible": 1000.0, "tipoIva": 21.0, "asientoNum": 1
    })
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "E2", "fecha": "2026-02-10",
        "baseImponible": 500.0, "tipoIva": 10.0, "asientoNum": 2
    })
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "E3", "fecha": "2026-03-05",
        "baseImponible": 200.0, "tipoIva": 4.0, "asientoNum": 3
    })
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "E4", "fecha": "2026-03-20",
        "baseImponible": 300.0, "tipoIva": 0.0, "asientoNum": 4
    })

    # Recibidas en T1 2026
    client.post("/hoja/1/facturas", json={
        "tipo": "recibida", "terceroId": pro_id, "numeroFactura": "R1", "fecha": "2026-01-20",
        "baseImponible": 400.0, "tipoIva": 21.0, "asientoNum": 5
    })
    client.post("/hoja/1/facturas", json={
        "tipo": "recibida", "terceroId": pro_id, "numeroFactura": "R2", "fecha": "2026-02-28",
        "baseImponible": 100.0, "tipoIva": 10.0, "asientoNum": 6
    })


def test_resumen_t1_resultado_conocido(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, pro_id = _crear_terceros_base(client)
    _poblar_datos_t1_2026(client, cli_id, pro_id)

    r = client.get("/hoja/1/iva/resumen?anio=2026")
    assert r.status_code == 200
    data = r.json()
    assert data["anio"] == 2000 + 26
    t1 = next(t for t in data["trimestres"] if t["trimestre"] == 1)

    assert Decimal(str(t1["repercutido"]["base"])) == Decimal("2000.00")
    assert Decimal(str(t1["repercutido"]["cuota"])) == Decimal("268.00")
    assert Decimal(str(t1["soportado"]["base"])) == Decimal("500.00")
    assert Decimal(str(t1["soportado"]["cuota"])) == Decimal("94.00")
    assert Decimal(str(t1["resultado"])) == Decimal("174.00")
    assert t1["estado"] == "a_ingresar"
    assert t1["numAnuladasExcluidas"] == 0

    por_tipo_rep = {Decimal(str(x["tipoIva"])): (Decimal(str(x["base"])), Decimal(str(x["cuota"]))) for x in t1["repercutido"]["porTipo"]}
    assert por_tipo_rep[Decimal("21.00")] == (Decimal("1000.00"), Decimal("210.00"))
    assert por_tipo_rep[Decimal("10.00")] == (Decimal("500.00"), Decimal("50.00"))
    assert por_tipo_rep[Decimal("4.00")] == (Decimal("200.00"), Decimal("8.00"))
    assert por_tipo_rep[Decimal("0.00")] == (Decimal("300.00"), Decimal("0.00"))


def test_libros_repercutido_y_soportado_separados_y_totales(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, pro_id = _crear_terceros_base(client)
    _poblar_datos_t1_2026(client, cli_id, pro_id)

    # Libro Repercutido
    r_rep = client.get("/hoja/1/iva/libro?libro=repercutido")
    assert r_rep.status_code == 200
    d_rep = r_rep.json()
    assert d_rep["libro"] == "repercutido"
    assert len(d_rep["facturas"]) == 4
    assert all(f["tipo"] == "emitida" for f in d_rep["facturas"])
    assert Decimal(str(d_rep["totales"]["base"])) == Decimal("2000.00")
    assert Decimal(str(d_rep["totales"]["cuota"])) == Decimal("268.00")
    assert d_rep["totales"]["numFacturas"] == 4

    # Libro Soportado
    r_sop = client.get("/hoja/1/iva/libro?libro=soportado")
    assert r_sop.status_code == 200
    d_sop = r_sop.json()
    assert d_sop["libro"] == "soportado"
    assert len(d_sop["facturas"]) == 2
    assert all(f["tipo"] == "recibida" for f in d_sop["facturas"])
    assert Decimal(str(d_sop["totales"]["base"])) == Decimal("500.00")
    assert Decimal(str(d_sop["totales"]["cuota"])) == Decimal("94.00")


def test_fechas_limite_trimestres(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_base(client)

    fechas_prueba = [
        ("2026-01-01", 1, 1),
        ("2026-03-31", 1, 2),
        ("2026-04-01", 2, 3),
        ("2026-06-30", 2, 4),
        ("2026-07-01", 3, 5),
        ("2026-12-31", 4, 6),
        ("2025-12-31", 0, 7),  # Fuera del año 2026
    ]

    for f, _, as_num in fechas_prueba:
        client.post("/hoja/1/facturas", json={
            "tipo": "emitida", "terceroId": cli_id, "numeroFactura": f"FAC-{as_num}",
            "fecha": f, "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": as_num
        })

    res = client.get("/hoja/1/iva/resumen?anio=2026").json()
    t_map = {t["trimestre"]: t for t in res["trimestres"]}

    assert Decimal(str(t_map[1]["repercutido"]["base"])) == Decimal("200.00")
    assert Decimal(str(t_map[2]["repercutido"]["base"])) == Decimal("200.00")
    assert Decimal(str(t_map[3]["repercutido"]["base"])) == Decimal("100.00")
    assert Decimal(str(t_map[4]["repercutido"]["base"])) == Decimal("100.00")
    assert Decimal(str(res["anual"]["repercutido"]["base"])) == Decimal("600.00")


def test_desde_y_hasta_inclusivos_y_orden(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_base(client)

    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "A1",
        "fecha": "2026-02-15", "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 2
    })
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "A2",
        "fecha": "2026-02-15", "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 1
    })
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "A3",
        "fecha": "2026-02-28", "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 3
    })

    r = client.get("/hoja/1/iva/libro?libro=repercutido&desde=2026-02-15&hasta=2026-02-28")
    assert r.status_code == 200
    facs = r.json()["facturas"]
    assert len(facs) == 3
    assert [f["asientoNum"] for f in facs] == [1, 2, 3]


def test_factura_anulada_aparece_en_libro_pero_no_suma(client, crear_hoja, crear_asiento):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_base(client)

    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F-ACTIVA",
        "fecha": "2026-02-01", "baseImponible": 1000.0, "tipoIva": 21.0, "asientoNum": 1
    })
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F-ANULADA",
        "fecha": "2026-02-02", "baseImponible": 500.0, "tipoIva": 21.0, "asientoNum": 2
    })

    # Anular el asiento 2 mediante contra-asiento
    a1 = crear_asiento(id=1)
    a2 = crear_asiento(id=2)
    a_contra = crear_asiento(id=3)
    a_contra["anulaA"] = 2
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [a1, a2, a_contra]))

    # Libro Repercutido
    libro = client.get("/hoja/1/iva/libro?libro=repercutido").json()
    assert len(libro["facturas"]) == 2
    f_anu = next(f for f in libro["facturas"] if f["asientoNum"] == 2)
    assert f_anu["anulada"] is True
    assert libro["numAnuladas"] == 1
    assert Decimal(str(libro["totales"]["base"])) == Decimal("1000.00")
    assert Decimal(str(libro["totales"]["cuota"])) == Decimal("210.00")
    assert libro["totales"]["numFacturas"] == 1

    # Resumen
    res = client.get("/hoja/1/iva/resumen?anio=2026").json()
    t1 = res["trimestres"][0]
    assert t1["numAnuladasExcluidas"] == 1
    assert Decimal(str(t1["repercutido"]["base"])) == Decimal("1000.00")
    assert Decimal(str(t1["repercutido"]["cuota"])) == Decimal("210.00")


def test_redondeo_suma_de_cuotas_guardadas(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_base(client)

    # Dos facturas con base 0.05 al 10% (cuota 0.01 cada una)
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F1",
        "fecha": "2026-01-10", "baseImponible": 0.05, "tipoIva": 10.0, "asientoNum": 1
    })
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F2",
        "fecha": "2026-01-11", "baseImponible": 0.05, "tipoIva": 10.0, "asientoNum": 2
    })

    libro = client.get("/hoja/1/iva/libro?libro=repercutido").json()
    assert Decimal(str(libro["totales"]["base"])) == Decimal("0.10")
    assert Decimal(str(libro["totales"]["cuota"])) == Decimal("0.02")


def test_solo_recibidas_a_compensar_y_resultado_cero(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, pro_id = _crear_terceros_base(client)

    # Solo recibida -> a_compensar
    client.post("/hoja/1/facturas", json={
        "tipo": "recibida", "terceroId": pro_id, "numeroFactura": "R1",
        "fecha": "2026-01-10", "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 1
    })
    res1 = client.get("/hoja/1/iva/resumen?anio=2026").json()
    t1 = res1["trimestres"][0]
    assert Decimal(str(t1["resultado"])) == Decimal("-21.00")
    assert t1["estado"] == "a_compensar"

    # Añadir emitida idéntica -> resultado 0.00 y estado cero
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "E1",
        "fecha": "2026-01-12", "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 2
    })
    res2 = client.get("/hoja/1/iva/resumen?anio=2026").json()
    t1_cero = res2["trimestres"][0]
    assert Decimal(str(t1_cero["resultado"])) == Decimal("0.00")
    assert t1_cero["estado"] == "cero"


def test_hoja_sin_facturas_todo_a_cero(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))

    libro = client.get("/hoja/1/iva/libro?libro=repercutido").json()
    assert libro["facturas"] == []
    assert Decimal(str(libro["totales"]["base"])) == Decimal("0.00")
    assert Decimal(str(libro["totales"]["cuota"])) == Decimal("0.00")
    assert len(libro["totalesPorTipo"]) == 4

    resumen = client.get("/hoja/1/iva/resumen?anio=2026").json()
    assert Decimal(str(resumen["anual"]["resultado"])) == Decimal("0.00")
    assert resumen["anual"]["estado"] == "cero"
    assert len(resumen["trimestres"]) == 4


def test_tercero_dado_de_baja_aparece_con_su_nombre(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_base(client)

    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F-BAJA",
        "fecha": "2026-01-10", "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 1
    })

    # Dar de baja al cliente
    client.delete(f"/terceros/{cli_id}")

    libro = client.get("/hoja/1/iva/libro?libro=repercutido").json()
    fac = libro["facturas"][0]
    assert fac["terceroNombre"] == "Cliente Alfa"
    assert fac["terceroNif"] == "A11111111"
    assert fac["terceroSubcuenta"] == "4300001"


def test_validaciones_y_errores_422(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))

    # Libro inválido
    assert client.get("/hoja/1/iva/libro?libro=otro").status_code == 422

    # Fecha inválida
    assert client.get("/hoja/1/iva/libro?libro=repercutido&desde=2026-02-31").status_code == 422

    # desde > hasta
    assert client.get("/hoja/1/iva/libro?libro=repercutido&desde=2026-05-01&hasta=2026-04-01").status_code == 422

    # Año no numérico o fuera de rango
    assert client.get("/hoja/1/iva/resumen?anio=dosmil").status_code == 422
    assert client.get("/hoja/1/iva/resumen?anio=1999").status_code == 422
    assert client.get("/hoja/1/iva/resumen?anio=2101").status_code == 422


def test_aislamiento_entre_usuarios_y_hojas(client, motor, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_base(client)
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F1",
        "fecha": "2026-01-10", "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 1
    })

    # Crear usuario 2 de verdad en BD
    with motor.begin() as conn:
        conn.exec_driver_sql(
            "INSERT OR IGNORE INTO usuario (id, email, nombre, password_hash, rol, activo, creado_en) VALUES "
            "(2, 'u2@example.com', 'Usuario 2', '!hash!', 'alumno', 1, '2026-01-01 00:00:00')"
        )
    u2 = SimpleNamespace(id=2, email="u2@example.com", nombre="Usuario 2", rol="alumno", activo=True)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2
        assert client.get("/hoja/1/iva/libro?libro=repercutido").status_code == 404
        assert client.get("/hoja/1/iva/resumen?anio=2026").status_code == 404
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig_override


def test_acceso_sin_sesion_rechazado_en_iva(client, crear_hoja):
    orig = main.app.dependency_overrides.pop(main.get_usuario_actual, None)
    try:
        assert client.get("/hoja/1/iva/libro?libro=repercutido").status_code == 401
        assert client.get("/hoja/1/iva/resumen?anio=2026").status_code == 401
    finally:
        if orig:
            main.app.dependency_overrides[main.get_usuario_actual] = orig