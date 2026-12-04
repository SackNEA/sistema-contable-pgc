"""Pruebas del módulo de Terceros (Clientes y Proveedores): creación, subcuentas, inmutabilidad y aislamiento."""
from types import SimpleNamespace


def test_crear_cliente_autogenera_4300001_y_luego_4300002(client):
    r1 = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Uno"})
    assert r1.status_code == 201
    c1 = r1.json()["tercero"]
    assert c1["subcuenta"] == "4300001"
    assert c1["tipo"] == "cliente"
    assert c1["nombre"] == "Cliente Uno"
    assert c1["activo"] is True

    r2 = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Dos"})
    assert r2.status_code == 201
    c2 = r2.json()["tercero"]
    assert c2["subcuenta"] == "4300002"


def test_crear_proveedor_autogenera_4000001(client):
    r = client.post("/terceros", json={"tipo": "proveedor", "nombre": "Proveedor Uno"})
    assert r.status_code == 201
    p1 = r.json()["tercero"]
    assert p1["subcuenta"] == "4000001"
    assert p1["tipo"] == "proveedor"


def test_subcuenta_manual_valida(client):
    r = client.post(
        "/terceros",
        json={"tipo": "cliente", "nombre": "Cliente Manual", "subcuenta": "4300050"},
    )
    assert r.status_code == 201
    assert r.json()["tercero"]["subcuenta"] == "4300050"

    # La siguiente autogenerada salta a 4300051
    r_sig = client.get("/terceros/siguiente-subcuenta?tipo=cliente")
    assert r_sig.status_code == 200
    assert r_sig.json()["siguiente"] == "4300051"


def test_subcuenta_prefijo_incorrecto_rechazado(client):
    r = client.post(
        "/terceros",
        json={"tipo": "cliente", "nombre": "Cliente Malo", "subcuenta": "4000001"},
    )
    assert r.status_code == 400
    assert "430" in r.json()["detail"]


def test_subcuenta_longitud_distinta_de_7_rechazada(client):
    r_corta = client.post(
        "/terceros",
        json={"tipo": "cliente", "nombre": "Corta", "subcuenta": "430001"},
    )
    assert r_corta.status_code == 422

    r_larga = client.post(
        "/terceros",
        json={"tipo": "cliente", "nombre": "Larga", "subcuenta": "43000001"},
    )
    assert r_larga.status_code == 422


def test_subcuenta_con_letras_rechazada(client):
    r = client.post(
        "/terceros",
        json={"tipo": "cliente", "nombre": "Con Letras", "subcuenta": "430000A"},
    )
    assert r.status_code == 422


def test_subcuenta_duplicada_da_409(client):
    client.post("/terceros", json={"tipo": "cliente", "nombre": "A", "subcuenta": "4300010"})
    r_dup = client.post("/terceros", json={"tipo": "cliente", "nombre": "B", "subcuenta": "4300010"})
    assert r_dup.status_code == 409
    assert "ya está en uso" in r_dup.json()["detail"]


def test_dos_usuarios_pueden_tener_la_misma_subcuenta_4300001(client, motor):
    import main

    # Sembrar el usuario 2 con el mismo mecanismo SQL que usa conftest.py para el usuario 1
    with motor.begin() as conexion:
        conexion.exec_driver_sql(
            "INSERT OR IGNORE INTO usuario "
            "(id, email, nombre, password_hash, rol, activo, creado_en) VALUES "
            "(2, 'u2@example.com', 'Usuario 2', '!sin-contrasena!', 'alumno', 1, '2026-01-01 00:00:00')"
        )

    r1 = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Usuario 1"})
    assert r1.status_code == 201
    assert r1.json()["tercero"]["subcuenta"] == "4300001"

    u2 = SimpleNamespace(id=2, email="u2@example.com", nombre="Usuario 2", rol="alumno", activo=True)
    override_previo = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2
        r2 = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Usuario 2"})
        assert r2.status_code == 201
        assert r2.json()["tercero"]["subcuenta"] == "4300001"
    finally:
        if override_previo:
            main.app.dependency_overrides[main.get_usuario_actual] = override_previo
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)


def test_usuario_no_ve_edita_ni_borra_terceros_de_otro(client, motor):
    r_crear = client.post("/terceros", json={"tipo": "cliente", "nombre": "Privado U1"})
    t_id = r_crear.json()["tercero"]["id"]

    # El usuario 2 debe existir en la BD: A6 crea su empresa por defecto al
    # consultar y la FK de empresa_usuario exige un usuario real.
    with motor.begin() as conexion:
        conexion.exec_driver_sql(
            "INSERT OR IGNORE INTO usuario "
            "(id, email, nombre, password_hash, rol, activo, creado_en) VALUES "
            "(2, 'u2@example.com', 'Usuario 2', '!sin-contrasena!', 'alumno', 1, '2026-01-01 00:00:00')"
        )

    # Simular acceso por parte del usuario 2
    u2 = SimpleNamespace(id=2, email="u2@example.com", nombre="Usuario 2", rol="alumno", activo=True)
    import main
    main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2

    assert client.get(f"/terceros/{t_id}").status_code == 404
    assert client.put(f"/terceros/{t_id}", json={"nombre": "Hack"}).status_code == 404
    assert client.delete(f"/terceros/{t_id}").status_code == 404
    assert client.get("/terceros").json() == []


def test_put_no_cambia_subcuenta_ni_tipo(client):
    r_orig = client.post("/terceros", json={"tipo": "cliente", "nombre": "Nombre Original", "sector": "Hostelería"})
    t_id = r_orig.json()["tercero"]["id"]

    # Intentar alterar tipo y subcuenta en el PUT
    r_put = client.put(
        f"/terceros/{t_id}",
        json={"nombre": "Nombre Editado", "tipo": "proveedor", "subcuenta": "4000001", "sector": "Turismo"},
    )
    assert r_put.status_code == 200
    t_mod = r_put.json()["tercero"]
    assert t_mod["nombre"] == "Nombre Editado"
    assert t_mod["sector"] == "Turismo"
    assert t_mod["tipo"] == "cliente"
    assert t_mod["subcuenta"] == "4300001"


def test_delete_es_baja_logica_y_reserva_subcuenta(client):
    client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente a Borrar"})
    r_del = client.delete("/terceros/1")
    assert r_del.status_code == 200
    assert r_del.json() == {"desactivado": True, "id": 1}

    # El listado estándar no lo devuelve
    lista_activos = client.get("/terceros").json()
    assert lista_activos == []

    # Se lista si se solicita incluir_baja
    lista_con_baja = client.get("/terceros?incluir_baja=true").json()
    assert len(lista_con_baja) == 1
    assert lista_con_baja[0]["activo"] is False

    # La siguiente subcuenta NO reutiliza 4300001
    r_sig = client.get("/terceros/siguiente-subcuenta?tipo=cliente")
    assert r_sig.json()["siguiente"] == "4300002"


def test_reactivar_tercero_con_put(client):
    client.post("/terceros", json={"tipo": "cliente", "nombre": "Reactivable"})
    client.delete("/terceros/1")
    assert client.get("/terceros").json() == []

    r_reactivar = client.put("/terceros/1", json={"activo": True})
    assert r_reactivar.status_code == 200
    assert r_reactivar.json()["tercero"]["activo"] is True
    assert len(client.get("/terceros").json()) == 1


def test_nif_repetido_devuelve_aviso_sin_error(client):
    r1 = client.post("/terceros", json={"tipo": "cliente", "nombre": "Empresa A", "cifNif": "B12345678"})
    assert r1.status_code == 201
    assert r1.json()["aviso"] is None

    # Segundo tercero activo con el mismo NIF genera aviso
    r2 = client.post("/terceros", json={"tipo": "proveedor", "nombre": "Empresa B", "cifNif": "b 12345678"})
    assert r2.status_code == 201
    assert r2.json()["aviso"] is not None
    assert "B12345678" in r2.json()["aviso"]


def test_nif_con_caracteres_no_validos_rechazado(client):
    r = client.post("/terceros", json={"tipo": "cliente", "nombre": "NIF Malo", "cifNif": "B-123.456/78"})
    assert r.status_code == 422


def test_nombre_vacio_rechazado(client):
    r = client.post("/terceros", json={"tipo": "cliente", "nombre": "   "})
    assert r.status_code == 422


def test_acceso_sin_sesion_rechazado(client):
    import main
    main.app.dependency_overrides.clear()

    assert client.get("/terceros").status_code == 401
    assert client.post("/terceros", json={"tipo": "cliente", "nombre": "X"}).status_code == 401