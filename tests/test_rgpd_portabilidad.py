"""
Tests para Fase 9 Parte 1: Consentimiento y Portabilidad de datos (Art. 20 RGPD).
"""
import main
from main import UsuarioDB


def test_registro_rechaza_si_no_acepta_privacidad(client):
    """El registro debe exigir aceptar la política de privacidad."""
    r = client.post("/auth/registro", json={
        "email": "rgpd_rechazo@test.com",
        "password": "Password123!",
        "aceptaPrivacidad": False,
    })
    assert r.status_code == 422


def test_exportar_todos_mis_datos_rgpd(client, Sesion):
    """El usuario autenticado puede exportar todos sus datos en un JSON estructurado."""
    with Sesion() as s:
        u = UsuarioDB(
            id=60,
            email="usuario_rgpd@test.com",
            nombre="Usuario Portabilidad",
            password_hash=main.ph.hash("pass123"),
            rol="alumno",
            activo=True,
            creado_en=main._ahora(),
            consentimiento_rgpd_en=main._ahora(),
        )
        s.add(u)
        s.commit()
        s.refresh(u)
        s.expunge(u)

    def _auth_user():
        with Sesion() as s:
            user = s.get(UsuarioDB, 60)
            s.expunge(user)
            return user

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # Petición de exportación
        r = client.get("/auth/exportar-datos")
        assert r.status_code == 200
        data = r.json()

        assert "perfil" in data
        assert data["perfil"]["email"] == "usuario_rgpd@test.com"
        assert "empresas" in data
        assert "hojasContables" in data
        assert "terceros" in data
        assert "facturas" in data
        assert "normativa" in data
        assert "RGPD" in data["normativa"]
        assert "Content-Disposition" in r.headers
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig