"""Pruebas del módulo de Facturas Emitidas y Recibidas: borradores, IVA, registro, avisos y anulaciones."""
from decimal import Decimal
from types import SimpleNamespace
from sqlalchemy import func, select
import main


def _crear_terceros_prueba(client):
    r_cli = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Alfa", "cifNif": "A11111111"})
    r_pro = client.post("/terceros", json={"tipo": "proveedor", "nombre": "Proveedor Beta", "cifNif": "B22222222"})
    return r_cli.json()["tercero"]["id"], r_pro.json()["tercero"]["id"]


def test_borrador_emitida_al_21(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_prueba(client)

    payload = {
        "tipo": "emitida",
        "terceroId": cli_id,
        "numeroFactura": "FAC-001",
        "fecha": "2026-03-10",
        "baseImponible": 1000.0,
        "tipoIva": 21.0,
    }
    r = client.post("/hoja/1/facturas/borrador", json=payload)
    assert r.status_code == 200
    d = r.json()
    assert Decimal(str(d["baseImponible"])) == Decimal("1000.00")
    assert Decimal(str(d["cuotaIva"])) == Decimal("210.00")
    assert Decimal(str(d["total"])) == Decimal("1210.00")

    asiento = d["asiento"]
    assert asiento["lineasDebe"] == [{"cuenta": "4300001", "monto": 1210.0}]
    assert asiento["lineasHaber"] == [
        {"cuenta": "700", "monto": 1000.0},
        {"cuenta": "477", "monto": 210.0},
    ]


def test_borrador_recibida_al_10(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    _, pro_id = _crear_terceros_prueba(client)

    payload = {
        "tipo": "recibida",
        "terceroId": pro_id,
        "numeroFactura": "REC-100",
        "fecha": "2026-03-11",
        "baseImponible": 500.0,
        "tipoIva": 10.0,
    }
    r = client.post("/hoja/1/facturas/borrador", json=payload)
    assert r.status_code == 200
    d = r.json()
    assert Decimal(str(d["cuotaIva"])) == Decimal("50.00")
    assert Decimal(str(d["total"])) == Decimal("550.00")

    asiento = d["asiento"]
    assert asiento["lineasDebe"] == [
        {"cuenta": "600", "monto": 500.0},
        {"cuenta": "472", "monto": 50.0},
    ]
    assert asiento["lineasHaber"] == [{"cuenta": "4000001", "monto": 550.0}]


def test_redondeo_iva(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_prueba(client)

    # Base 0.05 al 10% da cuota 0.01 (0.005 -> 0.01)
    r1 = client.post("/hoja/1/facturas/borrador", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F1", "fecha": "2026-03-01",
        "baseImponible": 0.05, "tipoIva": 10.0
    })
    assert r1.status_code == 200
    assert Decimal(str(r1.json()["cuotaIva"])) == Decimal("0.01")
    assert Decimal(str(r1.json()["total"])) == Decimal("0.06")

    # Base 33.33 al 21% da cuota 7.00 (6.9993 -> 7.00)
    r2 = client.post("/hoja/1/facturas/borrador", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F2", "fecha": "2026-03-01",
        "baseImponible": 33.33, "tipoIva": 21.0
    })
    assert r2.status_code == 200
    assert Decimal(str(r2.json()["cuotaIva"])) == Decimal("7.00")
    assert Decimal(str(r2.json()["total"])) == Decimal("40.33")


def test_iva_cero_sin_linea_477_472_y_total_igual_a_base(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_prueba(client)

    r = client.post("/hoja/1/facturas/borrador", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F0", "fecha": "2026-03-01",
        "baseImponible": 200.0, "tipoIva": 0.0
    })
    assert r.status_code == 200
    d = r.json()
    assert Decimal(str(d["cuotaIva"])) == Decimal("0.00")
    assert Decimal(str(d["total"])) == Decimal("200.00")
    assert d["asiento"]["lineasHaber"] == [{"cuenta": "700", "monto": 200.0}]


def test_tipo_iva_no_permitido_y_base_invalida(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_prueba(client)

    # IVA 15% no permitido
    r_iva = client.post("/hoja/1/facturas/borrador", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F", "fecha": "2026-03-01",
        "baseImponible": 100.0, "tipoIva": 15.0
    })
    assert r_iva.status_code == 422
    assert "Tipo de IVA no permitido" in r_iva.json()["detail"]

    # Base 0 o negativa
    assert client.post("/hoja/1/facturas/borrador", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F", "fecha": "2026-03-01",
        "baseImponible": 0.0, "tipoIva": 21.0
    }).status_code == 422

    assert client.post("/hoja/1/facturas/borrador", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F", "fecha": "2026-03-01",
        "baseImponible": -50.0, "tipoIva": 21.0
    }).status_code == 422


def test_incompatibilidad_tipo_tercero_y_factura(client, motor, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, pro_id = _crear_terceros_prueba(client)

    # Cliente en recibida
    r1 = client.post("/hoja/1/facturas/borrador", json={
        "tipo": "recibida", "terceroId": cli_id, "numeroFactura": "R", "fecha": "2026-03-01",
        "baseImponible": 100.0, "tipoIva": 21.0
    })
    assert r1.status_code == 422

    # Proveedor en emitida
    r2 = client.post("/hoja/1/facturas/borrador", json={
        "tipo": "emitida", "terceroId": pro_id, "numeroFactura": "E", "fecha": "2026-03-01",
        "baseImponible": 100.0, "tipoIva": 21.0
    })
    assert r2.status_code == 422

    # Tercero dado de baja
    client.delete(f"/terceros/{cli_id}")
    r3 = client.post("/hoja/1/facturas/borrador", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "E", "fecha": "2026-03-01",
        "baseImponible": 100.0, "tipoIva": 21.0
    })
    assert r3.status_code == 422
    assert "dado de baja" in r3.json()["detail"]

    # Tercero de otro usuario
    with motor.begin() as conn:
        conn.exec_driver_sql(
            "INSERT OR IGNORE INTO usuario (id, email, nombre, password_hash, rol, activo, creado_en) VALUES "
            "(2, 'u2@example.com', 'Usuario 2', '!hash!', 'alumno', 1, '2026-01-01 00:00:00')"
        )
    u2 = SimpleNamespace(id=2, email="u2@example.com", nombre="Usuario 2", rol="alumno", activo=True)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2
        r_t2 = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente U2"})
        t2_id = r_t2.json()["tercero"]["id"]
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig_override

    r4 = client.post("/hoja/1/facturas/borrador", json={
        "tipo": "emitida", "terceroId": t2_id, "numeroFactura": "E", "fecha": "2026-03-01",
        "baseImponible": 100.0, "tipoIva": 21.0
    })
    assert r4.status_code == 404


def test_contrapartida_incorrecta_y_valida(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, pro_id = _crear_terceros_prueba(client)

    # Emitida con cuenta 600 -> 422
    assert client.post("/hoja/1/facturas/borrador", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "E", "fecha": "2026-03-01",
        "baseImponible": 100.0, "tipoIva": 21.0, "cuentaContrapartida": "600"
    }).status_code == 422

    # Recibida con cuenta 700 -> 422
    assert client.post("/hoja/1/facturas/borrador", json={
        "tipo": "recibida", "terceroId": pro_id, "numeroFactura": "R", "fecha": "2026-03-01",
        "baseImponible": 100.0, "tipoIva": 21.0, "cuentaContrapartida": "700"
    }).status_code == 422

    # Recibida con cuenta de inmovilizado grupo 2 (ej. 213 Maquinaria) -> OK
    r_inm = client.post("/hoja/1/facturas/borrador", json={
        "tipo": "recibida", "terceroId": pro_id, "numeroFactura": "R", "fecha": "2026-03-01",
        "baseImponible": 3000.0, "tipoIva": 21.0, "cuentaContrapartida": "213"
    })
    assert r_inm.status_code == 200
    assert r_inm.json()["asiento"]["lineasDebe"][0]["cuenta"] == "213"


def test_registrar_factura_y_duplicidad_asiento(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    client.put("/hoja/2", json=crear_hoja(2, "Hoja 2"))
    cli_id, _ = _crear_terceros_prueba(client)

    payload = {
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F-01", "fecha": "2026-03-10",
        "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 5
    }
    r = client.post("/hoja/1/facturas", json=payload)
    assert r.status_code == 201
    assert r.json()["factura"]["asientoNum"] == 5
    assert r.json()["factura"]["anulada"] is False

    # Mismo asientoNum en la misma hoja da 409
    r_dup = client.post("/hoja/1/facturas", json={**payload, "numeroFactura": "F-02"})
    assert r_dup.status_code == 409
    assert "ya está asociado a otra factura" in r_dup.json()["detail"]

    # Mismo asientoNum en otra hoja del mismo usuario funciona OK
    r_otra = client.post("/hoja/2/facturas", json=payload)
    assert r_otra.status_code == 201


def test_numero_factura_repetido_aviso_sin_error_y_anulada(client, crear_hoja, crear_asiento):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_prueba(client)

    # 1. Registrar factura 1
    payload1 = {
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "REP-01", "fecha": "2026-03-01",
        "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 1
    }
    r1 = client.post("/hoja/1/facturas", json=payload1)
    assert r1.status_code == 201
    assert r1.json()["aviso"] is None

    # 2. Anular el asiento 1 en el diario
    a_orig = crear_asiento(id=1)
    a_contra = crear_asiento(id=2)
    a_contra["anulaA"] = 1
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [a_orig, a_contra]))

    facs = client.get("/hoja/1/facturas").json()
    assert facs[0]["anulada"] is True

    # 3. Registrar con el mismo número tras haber anulado la anterior: no genera aviso
    payload2 = {**payload1, "asientoNum": 3}
    r2 = client.post("/hoja/1/facturas", json=payload2)
    assert r2.status_code == 201
    assert r2.json()["aviso"] is None

    # 4. Registrar de nuevo con la factura 3 activa: genera aviso
    payload3 = {**payload1, "asientoNum": 4}
    r3 = client.post("/hoja/1/facturas", json=payload3)
    assert r3.status_code == 201
    assert r3.json()["aviso"] is not None
    assert "REP-01" in r3.json()["aviso"]


def test_get_facturas_filtros_y_orden(client, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, pro_id = _crear_terceros_prueba(client)

    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "E1", "fecha": "2026-03-15",
        "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 2
    })
    client.post("/hoja/1/facturas", json={
        "tipo": "recibida", "terceroId": pro_id, "numeroFactura": "R1", "fecha": "2026-03-01",
        "baseImponible": 200.0, "tipoIva": 10.0, "asientoNum": 1
    })
    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "E2", "fecha": "2026-03-20",
        "baseImponible": 300.0, "tipoIva": 21.0, "asientoNum": 3
    })

    # Ordenado por fecha asc
    todas = client.get("/hoja/1/facturas").json()
    assert [f["numeroFactura"] for f in todas] == ["R1", "E1", "E2"]

    # Filtro por tipo
    emitidas = client.get("/hoja/1/facturas?tipo=emitida").json()
    assert len(emitidas) == 2
    assert all(f["tipo"] == "emitida" for f in emitidas)

    # Filtro por rango de fechas
    rango = client.get("/hoja/1/facturas?desde=2026-03-05&hasta=2026-03-18").json()
    assert len(rango) == 1
    assert rango[0]["numeroFactura"] == "E1"


def test_aislamiento_usuario_b_no_puede_ver_ni_crear_en_hoja_de_a(client, motor, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_prueba(client)

    # Crear usuario 2 en BD
    with motor.begin() as conn:
        conn.exec_driver_sql(
            "INSERT OR IGNORE INTO usuario (id, email, nombre, password_hash, rol, activo, creado_en) VALUES "
            "(2, 'u2@example.com', 'Usuario 2', '!hash!', 'alumno', 1, '2026-01-01 00:00:00')"
        )
    u2 = SimpleNamespace(id=2, email="u2@example.com", nombre="Usuario 2", rol="alumno", activo=True)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2
        assert client.get("/hoja/1/facturas").status_code == 404
        assert client.post("/hoja/1/facturas", json={
            "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "X", "fecha": "2026-03-01",
            "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 1
        }).status_code == 404
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig_override


def test_eliminar_hoja_elimina_facturas_en_cascada(client, Sesion, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_prueba(client)

    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F", "fecha": "2026-03-01",
        "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 1
    })

    with Sesion() as s:
        assert s.scalar(select(func.count()).select_from(main.FacturaDB)) == 1

    client.delete("/hoja/1")

    with Sesion() as s:
        assert s.scalar(select(func.count()).select_from(main.FacturaDB)) == 0


def test_eliminar_cuenta_con_terceros_y_facturas_no_falla(client, Sesion, crear_hoja):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    cli_id, _ = _crear_terceros_prueba(client)

    client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": cli_id, "numeroFactura": "F", "fecha": "2026-03-01",
        "baseImponible": 100.0, "tipoIva": 21.0, "asientoNum": 1
    })

    hash_pw = main.ph.hash("secret_pw_123")
    with Sesion() as s:
        u = s.get(main.UsuarioDB, 1)
        u.password_hash = hash_pw
        s.commit()

    def _obtener_usuario_real(s: main.Session = main.Depends(main.get_session)):
        return s.get(main.UsuarioDB, 1)

    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = _obtener_usuario_real
        r_del = client.request("DELETE", "/auth/me", json={"password": "secret_pw_123"})
        assert r_del.status_code == 200
        assert r_del.json() == {"eliminada": True}
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)

    with Sesion() as s:
        assert s.scalar(select(func.count()).select_from(main.FacturaDB)) == 0
        assert s.scalar(select(func.count()).select_from(main.TerceroDB)) == 0
        assert s.scalar(select(func.count()).select_from(main.UsuarioDB)) == 0


def test_acceso_facturas_sin_sesion_rechazado(client, crear_hoja):
    orig = main.app.dependency_overrides.pop(main.get_usuario_actual, None)
    try:
        assert client.get("/hoja/1/facturas").status_code == 401
        assert client.post("/hoja/1/facturas/borrador", json={}).status_code == 401
        assert client.post("/hoja/1/facturas", json={}).status_code == 401
    finally:
        if orig:
            main.app.dependency_overrides[main.get_usuario_actual] = orig