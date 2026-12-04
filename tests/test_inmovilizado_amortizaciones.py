"""
Tests para Fase 10 Parte 1: Inmovilizado, cuadro de amortización y asiento borrador (681 a 281).
"""
import main
from main import UsuarioDB


def test_flujo_completo_inmovilizado_y_asiento_amortizacion(client, Sesion):
    """Crea un activo (portátil), calcula su cuadro y genera el asiento 681 a 281."""
    with Sesion() as s:
        u = UsuarioDB(
            id=90,
            email="contable_inm@test.com",
            nombre="Contable Inmovilizado",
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
            usr = s.get(UsuarioDB, 90)
            s.expunge(usr)
            return usr

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # 1. Crear empresa y hoja
        r_emp = client.post("/empresas", json={"nombre": "Empresa Amortizaciones"})
        assert r_emp.status_code == 201
        emp_id = r_emp.json()["id"]

        r_hoja = client.put("/hoja/1", json={"id": 1, "nombre": "Diario 2026", "asientos": []})
        assert r_hoja.status_code == 200

        # 2. Dar de alta un elemento de inmovilizado: Ordenador 1.200 € a 4 años (300 €/año)
        payload_activo = {
            "nombre": "Ordenador Servidor",
            "cuentaActivo": "217",
            "fechaAdquisicion": "2026-01-15",
            "precioAdquisicion": 1200.0,
            "valorResidual": 0.0,
            "vidaUtilAnios": 4,
        }
        r_act = client.post("/inmovilizado", json=payload_activo, headers={"X-Empresa-Id": str(emp_id)})
        assert r_act.status_code == 201
        activo_id = r_act.json()["id"]
        assert float(r_act.json()["cuotaAnualEstimada"]) == 300.0

        # 3. Consultar cuadro de amortización proyectado
        r_cuadro = client.get(f"/inmovilizado/{activo_id}/cuadro")
        assert r_cuadro.status_code == 200
        filas = r_cuadro.json()["cuadro"]
        assert len(filas) == 4
        assert filas[0]["anio"] == 2026
        assert filas[0]["cuota"] == 300.0
        assert filas[0]["valorNetoContable"] == 900.0
        assert filas[3]["valorNetoContable"] == 0.0

        # 4. Generar asiento borrador de amortización para 2026: 681 a 281
        r_asiento = client.post("/hoja/1/inmovilizado/asiento-borrador?anio=2026", headers={"X-Empresa-Id": str(emp_id)})
        assert r_asiento.status_code == 200
        data_asiento = r_asiento.json()
        assert data_asiento["totalAmortizacion"] == 300.0

        asiento = data_asiento["asiento"]
        assert asiento["fecha"] == "2026-12-31"
        assert asiento["lineasDebe"][0]["cuenta"] == "681"
        assert asiento["lineasDebe"][0]["monto"] == 300.0
        assert asiento["lineasHaber"][0]["cuenta"] == "281"
        assert asiento["lineasHaber"][0]["monto"] == 300.0
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig