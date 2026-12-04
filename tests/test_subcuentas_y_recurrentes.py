"""
Tests para Fase 10 Parte 5: Subcuentas personalizadas y asientos recurrentes (PGC).
"""
import main
from main import UsuarioDB


def test_subcuentas_personalizadas_y_plantillas_recurrentes(client, Sesion):
    """Crea subcuenta 6280001 (Luz), crea plantilla recurrente de alquiler cuadrada y genera asiento."""
    with Sesion() as s:
        u = s.get(UsuarioDB, 98)
        if not u:
            u = UsuarioDB(
                id=98,
                email="director_admin@test.com",
                nombre="Director Administrativo",
                password_hash=main.ph.hash("pass123"),
                rol="alumno",
                activo=True,
                creado_en=main._ahora(),
            )
            s.add(u)
            s.commit()
            s.refresh(u)
            s.expunge(u)

    def _auth_user():
        with Sesion() as s:
            usr = s.get(UsuarioDB, 98)
            s.expunge(usr)
            return usr

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # 1. Crear empresa
        r_emp = client.post("/empresas", json={"nombre": "Empresa Recurrentes"})
        assert r_emp.status_code == 201
        emp_id = r_emp.json()["id"]

        # 2. Crear subcuenta propia 6280001 (Electricidad Iberdrola)
        r_sub = client.post("/subcuentas", json={
            "codigo": "6280001",
            "descripcion": "Electricidad Sede Central",
        }, headers={"X-Empresa-Id": str(emp_id)})
        assert r_sub.status_code == 201
        assert r_sub.json()["codigo"] == "6280001"
        assert r_sub.json()["cuentaPadre"] == "628"

        # Listar subcuentas
        r_list_sub = client.get("/subcuentas", headers={"X-Empresa-Id": str(emp_id)})
        assert r_list_sub.status_code == 200
        assert len(r_list_sub.json()) == 1

        # 3. Crear plantilla de asiento recurrente de Alquiler de oficina:
        #    Debe: 621 (1.000€) + 472 (210€) = 1.210€
        #    Haber: 4751 (190€) + 572 (1.020€) = 1.210€ (Cuadrado perfecto)
        payload_plantilla = {
            "nombre": "Alquiler Mensual Sede",
            "periodicidad": "mensual",
            "conceptoDefecto": "Alquiler mensual oficina",
            "lineasDebe": [
                {"cuenta": "621", "monto": 1000.0},
                {"cuenta": "472", "monto": 210.0},
            ],
            "lineasHaber": [
                {"cuenta": "4751", "monto": 190.0},
                {"cuenta": "572", "monto": 1020.0},
            ],
        }
        r_rec = client.post("/asientos-recurrentes", json=payload_plantilla, headers={"X-Empresa-Id": str(emp_id)})
        assert r_rec.status_code == 201
        plantilla_id = r_rec.json()["id"]

        # 4. Generar asiento para una hoja
        r_hoja = client.put("/hoja/5", json={"id": 5, "nombre": "Diario 2026", "asientos": []})
        assert r_hoja.status_code == 200

        r_gen = client.post(f"/hoja/5/asientos-recurrentes/{plantilla_id}/generar?fecha=2026-03-01")
        assert r_gen.status_code == 200
        asiento = r_gen.json()["asiento"]

        assert asiento["fecha"] == "2026-03-01"
        assert len(asiento["lineasDebe"]) == 2
        assert len(asiento["lineasHaber"]) == 2
        debe = sum(l["monto"] for l in asiento["lineasDebe"])
        haber = sum(l["monto"] for l in asiento["lineasHaber"])
        assert debe == haber == 1210.0
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig