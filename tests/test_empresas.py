"""Pruebas del módulo de Empresas, Miembros y Roles (Fase 7 Parte 2)."""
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
        # Objeto cargado de verdad en la base de datos
        return u


def test_crear_empresa_queda_como_admin_y_aparece_en_listado(client):
    r = client.post("/empresas", json={"nombre": "Mi Nueva Empresa"})
    assert r.status_code == 201
    datos = r.json()
    assert datos["nombre"] == "Mi Nueva Empresa"
    assert datos["rol"] == "admin"
    empresa_id = datos["id"]

    # Aparece en el listado
    r_lista = client.get("/empresas")
    assert r_lista.status_code == 200
    empresas = r_lista.json()
    emp = next((e for e in empresas if e["id"] == empresa_id), None)
    assert emp is not None
    assert emp["nombre"] == "Mi Nueva Empresa"
    assert emp["rol"] == "admin"


def test_limite_10_empresas_por_usuario(client):
    for i in range(1, 11):
        r = client.post("/empresas", json={"nombre": f"Empresa {i}"})
        assert r.status_code == 201

    r_limite = client.post("/empresas", json={"nombre": "Empresa 11"})
    assert r_limite.status_code == 400
    assert "máximo 10 empresas" in r_limite.json()["detail"]


def test_crear_empresa_nombre_vacio_o_espacios_rechazado(client):
    assert client.post("/empresas", json={"nombre": ""}).status_code == 422
    assert client.post("/empresas", json={"nombre": "   "}).status_code == 422


def test_get_empresas_crea_empresa_por_defecto_idempotente(client):
    # Sin haber creado empresas previamente, GET /empresas crea "Mi empresa"
    r1 = client.get("/empresas")
    assert r1.status_code == 200
    lista1 = r1.json()
    assert len(lista1) == 1
    assert lista1[0]["nombre"] == "Mi empresa"
    assert lista1[0]["rol"] == "admin"

    # Una segunda llamada no crea otra
    r2 = client.get("/empresas")
    assert r2.status_code == 200
    lista2 = r2.json()
    assert len(lista2) == 1
    assert lista2[0]["id"] == lista1[0]["id"]


def test_segundo_usuario_aislamiento_y_404(client, motor, Sesion):
    _crear_segundo_usuario(motor, uid=2, email="u2@example.com", nombre="Usuario 2")

    # Usuario 1 crea su empresa
    r_emp = client.post("/empresas", json={"nombre": "Empresa Privada U1"})
    emp_id = r_emp.json()["id"]

    # Cambiar autenticación al Usuario 2 (creado en BD)
    u2 = _autenticar_como(Sesion, 2)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2

        # Usuario 2 no ve la empresa de Usuario 1
        r_u2 = client.get("/empresas")
        assert not any(e["id"] == emp_id for e in r_u2.json())

        # Intentar acceder a miembros o renombrarla da 404
        assert client.get(f"/empresas/{emp_id}/miembros").status_code == 404
        assert client.put(f"/empresas/{emp_id}", json={"nombre": "Hack"}).status_code == 404
        assert client.get("/empresas/activa", headers={"X-Empresa-Id": str(emp_id)}).status_code == 404
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)


def test_admin_anade_segundo_usuario_contable_y_permisos_403(client, motor, Sesion):
    _crear_segundo_usuario(motor, uid=2, email="u2@example.com", nombre="Usuario 2")

    # Usuario 1 crea empresa
    r_emp = client.post("/empresas", json={"nombre": "Empresa Compartida"})
    emp_id = r_emp.json()["id"]

    # Usuario 1 añade a Usuario 2 como contable
    r_add = client.post(
        f"/empresas/{emp_id}/miembros",
        json={"email": "u2@example.com", "rol": "contable"},
    )
    assert r_add.status_code == 201
    assert r_add.json()["email"] == "u2@example.com"
    assert r_add.json()["rol"] == "contable"

    # Intentar añadirlo de nuevo da 409
    assert client.post(f"/empresas/{emp_id}/miembros", json={"email": "u2@example.com", "rol": "lector"}).status_code == 409

    # Usuario 2 ahora ve la empresa como contable
    u2 = _autenticar_como(Sesion, 2)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2

        r_u2_lista = client.get("/empresas")
        emp_u2 = next(e for e in r_u2_lista.json() if e["id"] == emp_id)
        assert emp_u2["rol"] == "contable"

        # Usuario 2 puede consultar miembros
        assert client.get(f"/empresas/{emp_id}/miembros").status_code == 200

        # Pero no puede renombrar ni añadir miembros (403)
        assert client.put(f"/empresas/{emp_id}", json={"nombre": "Cambio"}).status_code == 403
        assert client.post(f"/empresas/{emp_id}/miembros", json={"email": "nadie@example.com", "rol": "lector"}).status_code == 403
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)


def test_cambio_de_rol_y_proteccion_ultimo_admin(client, motor, Sesion):
    _crear_segundo_usuario(motor, uid=2, email="u2@example.com", nombre="Usuario 2")

    r_emp = client.post("/empresas", json={"nombre": "Empresa Roles"})
    emp_id = r_emp.json()["id"]

    # No se puede degradar al único admin de la empresa
    r_bajar = client.put(f"/empresas/{emp_id}/miembros/1", json={"rol": "contable"})
    assert r_bajar.status_code == 400
    assert "último administrador" in r_bajar.json()["detail"]

    # No se puede eliminar al único admin de la empresa
    r_del = client.delete(f"/empresas/{emp_id}/miembros/1")
    assert r_del.status_code == 400
    assert "último administrador" in r_del.json()["detail"]

    # Añadir a usuario 2 como admin
    client.post(f"/empresas/{emp_id}/miembros", json={"email": "u2@example.com", "rol": "admin"})

    # Ahora sí se puede cambiar el rol de usuario 1 a contable (porque queda usuario 2)
    r_bajar_ok = client.put(f"/empresas/{emp_id}/miembros/1", json={"rol": "contable"})
    assert r_bajar_ok.status_code == 200
    assert r_bajar_ok.json()["rol"] == "contable"


def test_miembro_puede_quitarse_a_si_mismo(client, motor, Sesion):
    _crear_segundo_usuario(motor, uid=2, email="u2@example.com", nombre="Usuario 2")

    r_emp = client.post("/empresas", json={"nombre": "Empresa Salida"})
    emp_id = r_emp.json()["id"]

    # Añadir usuario 2 como lector
    client.post(f"/empresas/{emp_id}/miembros", json={"email": "u2@example.com", "rol": "lector"})

    u2 = _autenticar_como(Sesion, 2)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2

        # Usuario 2 no puede expulsar a Usuario 1 (403)
        assert client.delete(f"/empresas/{emp_id}/miembros/1").status_code == 403

        # Pero Usuario 2 sí puede quitarse a sí mismo
        r_auto = client.delete(f"/empresas/{emp_id}/miembros/2")
        assert r_auto.status_code == 200
        assert r_auto.json() == {"eliminado": True}

        # Ya no ve la empresa
        assert client.get(f"/empresas/{emp_id}/miembros").status_code == 404
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)


def test_cabecera_x_empresa_id_validaciones(client):
    r_emp = client.post("/empresas", json={"nombre": "Empresa Header"})
    emp_id = r_emp.json()["id"]

    # Cabecera ausente -> 400
    r_sin = client.get("/empresas/activa")
    assert r_sin.status_code == 400
    assert "X-Empresa-Id" in r_sin.json()["detail"]

    # Cabecera no numérica -> 400
    r_str = client.get("/empresas/activa", headers={"X-Empresa-Id": "abc"})
    assert r_str.status_code == 400

    # Cabecera válida de mi empresa -> 200
    r_ok = client.get("/empresas/activa", headers={"X-Empresa-Id": str(emp_id)})
    assert r_ok.status_code == 200
    assert r_ok.json()["id"] == emp_id
    assert r_ok.json()["nombre"] == "Empresa Header"

    # Cabecera de empresa inexistente -> 404
    r_inex = client.get("/empresas/activa", headers={"X-Empresa-Id": "99999"})
    assert r_inex.status_code == 404