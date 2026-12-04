"""
Tests para Fase 9 Parte 3: Copia de seguridad completa por empresa en JSON.
"""
import main
from main import UsuarioDB, EmpresaDB, EmpresaUsuarioDB


def test_admin_puede_descargar_backup_de_su_empresa(client, Sesion):
    """El administrador de una empresa puede descargar toda la contabilidad en JSON."""
    with Sesion() as s:
        admin = UsuarioDB(
            id=80,
            email="admin_backup@test.com",
            nombre="Admin Backup",
            password_hash=main.ph.hash("pass123"),
            rol="alumno",
            activo=True,
            creado_en=main._ahora(),
        )
        s.add(admin)
        s.commit()
        s.refresh(admin)
        s.expunge(admin)

    def _auth_admin():
        with Sesion() as s:
            u = s.get(UsuarioDB, 80)
            s.expunge(u)
            return u

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_admin

    try:
        # 1. Crear empresa
        r_emp = client.post("/empresas", json={"nombre": "Empresa para Backup"})
        assert r_emp.status_code == 201
        emp_id = r_emp.json()["id"]

        # 2. Descargar backup como admin
        r_backup = client.get(f"/empresas/{emp_id}/backup")
        assert r_backup.status_code == 200
        data = r_backup.json()

        assert data["tipo"] == "copia_seguridad_empresa"
        assert data["empresa"]["nombre"] == "Empresa para Backup"
        assert "miembros" in data
        assert "hojasContables" in data
        assert "terceros" in data
        assert "facturas" in data
        assert "Content-Disposition" in r_backup.headers
        assert f"backup_empresa_{emp_id}_" in r_backup.headers["Content-Disposition"]
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig


def test_lector_no_puede_descargar_backup(client, Sesion):
    """Un usuario con rol lector no tiene permisos para descargar el backup (403)."""
    with Sesion() as s:
        emp = EmpresaDB(id=99, nombre="Empresa Privada", creada_en=main._ahora())
        s.add(emp)
        s.flush()
        lector = UsuarioDB(
            id=81,
            email="lector@test.com",
            nombre="Usuario Lector",
            password_hash=main.ph.hash("pass123"),
            rol="alumno",
            activo=True,
            creado_en=main._ahora(),
        )
        s.add(lector)
        s.flush()
        membresia = EmpresaUsuarioDB(
            empresa_id=emp.id,
            usuario_id=lector.id,
            rol="lector",
            creada_en=main._ahora(),
        )
        s.add(membresia)
        s.commit()

    def _auth_lector():
        with Sesion() as s:
            u = s.get(UsuarioDB, 81)
            s.expunge(u)
            return u

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_lector

    try:
        r = client.get("/empresas/99/backup")
        assert r.status_code == 403
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig