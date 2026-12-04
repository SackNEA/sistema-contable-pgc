"""
Tests para Fase 8: Estado es_premium en empresas.
"""
import main
from main import UsuarioDB


def test_empresa_nace_no_premium_y_admin_puede_cambiarlo(client, Sesion):
    with Sesion() as s:
        u = s.get(UsuarioDB, 50)
        if not u:
            u = UsuarioDB(
                id=50,
                email="admin_prem@test.com",
                nombre="Admin Premium",
                password_hash=main.ph.hash("pass123"),
                rol="admin",
                activo=True,
                creado_en=main._ahora(),
            )
            s.add(u)
            s.commit()
            s.refresh(u)
            s.expunge(u)

    def _auth_user():
        with Sesion() as s:
            user = s.get(UsuarioDB, 50)
            s.expunge(user)
            return user

    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # 1. Crear empresa: debe nacer con esPremium=False
        r = client.post("/empresas", json={"nombre": "Empresa Test Premium"})
        assert r.status_code == 201
        data = r.json()
        emp_id = data["id"]
        assert data.get("esPremium") is False

        # 2. Activar premium
        r_prem = client.put(f"/empresas/{emp_id}/premium", json={"esPremium": True})
        assert r_prem.status_code == 200
        assert r_prem.json().get("esPremium") is True

        # 3. Listar empresas: refleja el cambio
        r_lista = client.get("/empresas")
        assert r_lista.status_code == 200
        emp = [e for e in r_lista.json() if e["id"] == emp_id][0]
        assert emp.get("esPremium") is True

        # 4. Alternar premium (toggle sin cuerpo)
        r_toggle = client.put(f"/empresas/{emp_id}/premium")
        assert r_toggle.status_code == 200
        assert r_toggle.json().get("esPremium") is False
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig_override