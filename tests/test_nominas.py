"""
Tests para Fase 10 Parte 2: Cálculo contable de nóminas y asiento del PGC (640, 649, 4751, 476, 572).
"""
import main
from main import UsuarioDB


def test_asiento_nomina_calcula_y_cuadra_perfectamente(client, Sesion):
    """Verifica que una nómina de 2.000€ brutos cuadre el Debe (640+649) con el Haber (4751+476+572)."""
    with Sesion() as s:
        u = s.get(UsuarioDB, 95)
        if not u:
            u = UsuarioDB(
                id=95,
                email="rrhh@test.com",
                nombre="Responsable RRHH",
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
            usr = s.get(UsuarioDB, 95)
            s.expunge(usr)
            return usr

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # Crear hoja de diario
        r_hoja = client.put("/hoja/2", json={"id": 2, "nombre": "Diario Nóminas", "asientos": []})
        assert r_hoja.status_code == 200

        # Sueldo bruto: 2.000 €, IRPF: 15% (300 €), SS Trabajador: 6.35% (127 €), SS Empresa: 30% (600 €)
        payload_nomina = {
            "sueldoBruto": 2000.0,
            "porcentajeIrpf": 15.0,
            "ssTrabajadorPorcentaje": 6.35,
            "ssEmpresaPorcentaje": 30.0,
            "fecha": "2026-01-31",
            "concepto": "Nómina Enero - Ingeniero",
            "cuentaPago": "572",
        }
        r = client.post("/hoja/2/nominas/asiento-borrador", json=payload_nomina)
        assert r.status_code == 200
        data = r.json()

        resumen = data["resumen"]
        assert resumen["sueldoBruto"] == 2000.0
        assert resumen["retencionIrpf"] == 300.0
        assert resumen["ssTrabajador"] == 127.0
        assert resumen["sueldoNeto"] == 1573.0  # 2000 - 300 - 127
        assert resumen["ssEmpresaGasto"] == 600.0
        assert resumen["totalSeguridadSocial476"] == 727.0  # 600 + 127
        assert resumen["costeTotalEmpresa"] == 2600.0  # 2000 + 600

        # Verificar cuadre estricto del asiento contable
        asiento = data["asiento"]
        debe = sum(l["monto"] for l in asiento["lineasDebe"])
        haber = sum(l["monto"] for l in asiento["lineasHaber"])
        assert round(debe, 2) == round(haber, 2)
        assert debe == 2600.0
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig