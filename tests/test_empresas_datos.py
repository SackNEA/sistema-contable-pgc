"""Pruebas de asignación de empresa_id en hojas, terceros y facturas (Fase 7 Parte 3)."""
from sqlalchemy import select
import main


def _crear_segundo_usuario(motor, uid=2, email="u2@example.com", nombre="Usuario 2"):
    with motor.begin() as conexion:
        conexion.exec_driver_sql(
            "INSERT OR IGNORE INTO usuario "
            "(id, email, nombre, password_hash, rol, activo, creado_en) VALUES "
            f"({uid}, '{email}', '{nombre}', '!hash!', 'alumno', 1, '2026-01-01 00:00:00')"
        )


def _autenticar_como(Sesion, uid):
    with Sesion() as s:
        u = s.get(main.UsuarioDB, uid)
        _ = (u.id, u.email, u.nombre, u.rol, u.activo)
        return u


def test_sin_cabecera_crea_hoja_con_empresa_por_defecto_idempotente(client, Sesion, crear_hoja):
    # Sin cabecera: PUT /hoja crea la hoja asignando la empresa por defecto
    r1 = client.put("/hoja/1", json=crear_hoja(1, "Hoja Sin Header"))
    assert r1.status_code == 200

    r_emp = client.get("/empresas")
    assert r_emp.status_code == 200
    empresas = r_emp.json()
    assert len(empresas) == 1
    empresa_def_id = empresas[0]["id"]

    with Sesion() as s:
        hoja_db = s.scalar(select(main.HojaDB).where(main.HojaDB.usuario_id == 1, main.HojaDB.id == 1))
        assert hoja_db.empresa_id == empresa_def_id

    # Una segunda petición de hoja no crea otra empresa por defecto
    r2 = client.put("/hoja/2", json=crear_hoja(2, "Hoja Dos"))
    assert r2.status_code == 200

    r_emp2 = client.get("/empresas")
    assert len(r_emp2.json()) == 1

    with Sesion() as s:
        hoja2_db = s.scalar(select(main.HojaDB).where(main.HojaDB.usuario_id == 1, main.HojaDB.id == 2))
        assert hoja2_db.empresa_id == empresa_def_id


def test_sin_cabecera_tercero_y_factura_heredan_empresa_por_defecto(client, Sesion, crear_hoja):
    r_hoja = client.put("/hoja/1", json=crear_hoja(1, "Hoja Principal"))
    assert r_hoja.status_code == 200

    r_emp = client.get("/empresas")
    empresa_def_id = r_emp.json()[0]["id"]

    # Tercero sin cabecera
    r_ter = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Defecto"})
    assert r_ter.status_code == 201
    ter_id = r_ter.json()["tercero"]["id"]

    with Sesion() as s:
        ter_db = s.get(main.TerceroDB, ter_id)
        assert ter_db.empresa_id == empresa_def_id

    # Factura asociada a la hoja: hereda empresa_id de la hoja
    r_fac = client.post("/hoja/1/facturas", json={
        "tipo": "emitida",
        "terceroId": ter_id,
        "numeroFactura": "FAC-001",
        "fecha": "2026-03-01",
        "baseImponible": 100.0,
        "tipoIva": 21.0,
        "asientoNum": 1
    })
    assert r_fac.status_code == 201
    fac_id = r_fac.json()["factura"]["id"]

    with Sesion() as s:
        fac_db = s.get(main.FacturaDB, fac_id)
        assert fac_db.empresa_id == empresa_def_id


def test_con_cabecera_empresa_especifica_guarda_en_esa_empresa(client, Sesion, crear_hoja):
    r_e2 = client.post("/empresas", json={"nombre": "Segunda Empresa S.L."})
    assert r_e2.status_code == 201
    emp2_id = r_e2.json()["id"]

    # Crear hoja con cabecera X-Empresa-Id
    headers = {"X-Empresa-Id": str(emp2_id)}
    r_hoja = client.put("/hoja/1", json=crear_hoja(1, "Hoja Empresa 2"), headers=headers)
    assert r_hoja.status_code == 200

    with Sesion() as s:
        hoja_db = s.scalar(select(main.HojaDB).where(main.HojaDB.usuario_id == 1, main.HojaDB.id == 1))
        assert hoja_db.empresa_id == emp2_id

    # Crear tercero con cabecera
    r_ter = client.post(
        "/terceros",
        json={"tipo": "cliente", "nombre": "Cliente Empresa 2"},
        headers=headers
    )
    assert r_ter.status_code == 201
    ter_id = r_ter.json()["tercero"]["id"]

    with Sesion() as s:
        ter_db = s.get(main.TerceroDB, ter_id)
        assert ter_db.empresa_id == emp2_id


def test_cabecera_empresa_ajena_o_invalida_rechazada(client, crear_hoja):
    # Cabecera no numérica -> 400
    assert client.put("/hoja/1", json=crear_hoja(1, "Test"), headers={"X-Empresa-Id": "invalida"}).status_code == 400
    assert client.post("/terceros", json={"tipo": "cliente", "nombre": "Test"}, headers={"X-Empresa-Id": "xyz"}).status_code == 400

    # Cabecera de empresa a la que no pertenece -> 404
    assert client.put("/hoja/1", json=crear_hoja(1, "Test"), headers={"X-Empresa-Id": "99999"}).status_code == 404
    assert client.post("/terceros", json={"tipo": "cliente", "nombre": "Test"}, headers={"X-Empresa-Id": "99999"}).status_code == 404


def test_permisos_lector_403_y_contable_ok(client, motor, Sesion, crear_hoja):
    _crear_segundo_usuario(motor, uid=2, email="u2@example.com", nombre="Usuario 2")

    # Usuario 1 crea empresa
    r_emp = client.post("/empresas", json={"nombre": "Empresa Control Roles"})
    emp_id = r_emp.json()["id"]

    # Usuario 1 añade a Usuario 2 como 'lector'
    client.post(f"/empresas/{emp_id}/miembros", json={"email": "u2@example.com", "rol": "lector"})

    u2 = _autenticar_como(Sesion, 2)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    headers = {"X-Empresa-Id": str(emp_id)}
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2

        # Usuario 2 como lector recibe 403 al crear hoja y al crear tercero
        assert client.put("/hoja/1", json=crear_hoja(1, "Hoja Lector"), headers=headers).status_code == 403
        assert client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Lector"}, headers=headers).status_code == 403

        # Cambiar a Usuario 1 y subir rol de Usuario 2 a 'contable'
        main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        r_rol = client.put(f"/empresas/{emp_id}/miembros/2", json={"rol": "contable"})
        assert r_rol.status_code == 200

        # Usuario 2 como contable ahora sí puede crear hoja y tercero
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2
        r_h_ok = client.put("/hoja/1", json=crear_hoja(1, "Hoja Contable"), headers=headers)
        assert r_h_ok.status_code == 200

        r_t_ok = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Contable"}, headers=headers)
        assert r_t_ok.status_code == 201
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)


def test_hoja_con_empresa_id_null_se_rellena_al_sincronizar(client, Sesion, crear_hoja):
    r1 = client.put("/hoja/1", json=crear_hoja(1, "Hoja Legacy"))
    assert r1.status_code == 200

    r_emp = client.get("/empresas")
    empresa_def_id = r_emp.json()[0]["id"]

    # Simular hoja legacy con empresa_id en NULL
    with Sesion() as s:
        hoja_db = s.scalar(select(main.HojaDB).where(main.HojaDB.usuario_id == 1, main.HojaDB.id == 1))
        hoja_db.empresa_id = None
        s.commit()

    with Sesion() as s:
        hoja_db = s.scalar(select(main.HojaDB).where(main.HojaDB.usuario_id == 1, main.HojaDB.id == 1))
        assert hoja_db.empresa_id is None

    # Al volver a guardar/sincronizar la hoja, se le asigna la empresa por defecto
    r2 = client.put("/hoja/1", json=crear_hoja(1, "Hoja Legacy Sincronizada", version=1))
    assert r2.status_code == 200

    with Sesion() as s:
        hoja_db = s.scalar(select(main.HojaDB).where(main.HojaDB.usuario_id == 1, main.HojaDB.id == 1))
        assert hoja_db.empresa_id == empresa_def_id