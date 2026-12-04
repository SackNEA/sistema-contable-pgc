"""Pruebas del módulo de Registro de Actividad y Auditoría (Fase 7 Parte 7)."""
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


def test_operaciones_sensibles_generan_auditoria(client, crear_hoja, crear_asiento):
    # Crear empresa
    r_emp = client.post("/empresas", json={"nombre": "Empresa Auditoria"})
    assert r_emp.status_code == 201
    emp_id = r_emp.json()["id"]
    headers = {"X-Empresa-Id": str(emp_id)}

    # 1. Crear hoja con asiento inicial (id=1) para que exista y pueda ser anulado
    a1 = crear_asiento(id=1)
    r_hoja = client.put("/hoja/1", json=crear_hoja(1, "Diario Audit", [a1]), headers=headers)
    assert r_hoja.status_code == 200

    # 2. Modificar hoja
    r_hoja_mod = client.put("/hoja/1", json=crear_hoja(1, "Diario Audit Modificado", [a1], version=1), headers=headers)
    assert r_hoja_mod.status_code == 200

    # 3. Crear tercero
    r_ter = client.post("/terceros", json={"tipo": "cliente", "nombre": "Cliente Audit"}, headers=headers)
    assert r_ter.status_code == 201
    ter_id = r_ter.json()["tercero"]["id"]

    # 4. Registrar factura
    r_fac = client.post("/hoja/1/facturas", json={
        "tipo": "emitida", "terceroId": ter_id, "numeroFactura": "FAC-AUDIT-1",
        "fecha": "2026-03-01", "baseImponible": 500.0, "tipoIva": 21.0, "asientoNum": 1
    })
    assert r_fac.status_code == 201

    # 5. Anular asiento con endpoint de asiento (ahora el asiento 1 sí existe en la hoja)
    asiento_contra = crear_asiento(id=2)
    asiento_contra["anulaA"] = 1
    r_anula = client.post("/asiento/1", json=asiento_contra)
    assert r_anula.status_code == 200

    # 6. Registrar exportación
    r_exp = client.post(f"/empresas/{emp_id}/actividad/exportar", json={
        "tipo": "diario_excel", "detalle": "Descarga de Excel del diario"
    })
    assert r_exp.status_code == 201

    # 7. Eliminar tercero
    r_del_ter = client.delete(f"/terceros/{ter_id}")
    assert r_del_ter.status_code == 200

    # 8. Eliminar hoja
    r_del_h = client.delete("/hoja/1")
    assert r_del_h.status_code == 200

    # Consultar registro de auditoría de la empresa
    r_audit = client.get(f"/empresas/{emp_id}/actividad")
    assert r_audit.status_code == 200
    acciones = [r["accion"] for r in r_audit.json()]

    assert "crear_hoja" in acciones
    assert "modificar_hoja" in acciones
    assert "crear_tercero" in acciones
    assert "registrar_factura" in acciones
    assert "anular_asiento" in acciones
    assert "exportar_diario_excel" in acciones
    assert "eliminar_tercero" in acciones
    assert "eliminar_hoja" in acciones


def test_solo_admin_puede_consultar_auditoria(client, motor, Sesion, crear_hoja):
    _crear_segundo_usuario(motor, uid=2, email="u2@example.com", nombre="Usuario 2")

    r_emp = client.post("/empresas", json={"nombre": "Empresa Permisos Audit"})
    emp_id = r_emp.json()["id"]

    # Generar un registro
    client.put("/hoja/1", json=crear_hoja(1, "Hoja Test"), headers={"X-Empresa-Id": str(emp_id)})

    # Añadir Usuario 2 como contable
    client.post(f"/empresas/{emp_id}/miembros", json={"email": "u2@example.com", "rol": "contable"})

    # Como Usuario 1 (admin): 200
    assert client.get(f"/empresas/{emp_id}/actividad").status_code == 200

    # Cambiar a Usuario 2 (contable): 403
    u2 = _autenticar_como(Sesion, 2)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2
        assert client.get(f"/empresas/{emp_id}/actividad").status_code == 403

        # Usuario 2 sí puede registrar un evento de exportación
        r_exp = client.post(f"/empresas/{emp_id}/actividad/exportar", json={
            "tipo": "iva_csv", "detalle": "Exportado por contable"
        })
        assert r_exp.status_code == 201
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)


def test_auditoria_aislamiento_empresa_ajena_404(client, motor, Sesion):
    _crear_segundo_usuario(motor, uid=2, email="u2@example.com", nombre="Usuario 2")

    r_emp = client.post("/empresas", json={"nombre": "Empresa U1"})
    emp_id = r_emp.json()["id"]

    # Usuario 2 no pertenece a la empresa de Usuario 1
    u2 = _autenticar_como(Sesion, 2)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2
        assert client.get(f"/empresas/{emp_id}/actividad").status_code == 404
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)