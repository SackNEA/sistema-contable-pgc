"""
Tests para Fase 10 Parte 6: Cuentas anuales abreviadas y estimación del Impuesto sobre Sociedades (630 a 4752).
"""
import main
from main import UsuarioDB


def test_calculo_cuentas_anuales_y_asiento_impuesto_sociedades_25(client, Sesion):
    """Con 10.000€ de ingresos (700) y 2.000€ de gastos (628), calcula beneficio de 8.000€ y 25% de IS (2.000€)."""
    with Sesion() as s:
        u = s.get(UsuarioDB, 99)
        if not u:
            u = UsuarioDB(
                id=99,
                email="director_fiscal@test.com",
                nombre="Director Fiscal",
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
            usr = s.get(UsuarioDB, 99)
            s.expunge(usr)
            return usr

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # 1. Crear hoja con ingresos (Ventas 700: 10.000€) y gastos (Suministros 628: 2.000€)
        r_hoja = client.put("/hoja/6", json={
            "id": 6,
            "nombre": "Diario Fiscal 2026",
            "asientos": [
                {
                    "id": 1,
                    "fecha": "2026-06-15",
                    "concepto": "Factura venta de mercaderías",
                    "lineasDebe": [{"cuenta": "430", "monto": 10000.0}],
                    "lineasHaber": [{"cuenta": "700", "monto": 10000.0}],
                },
                {
                    "id": 2,
                    "fecha": "2026-07-20",
                    "concepto": "Factura electricidad suministros",
                    "lineasDebe": [{"cuenta": "628", "monto": 2000.0}],
                    "lineasHaber": [{"cuenta": "410", "monto": 2000.0}],
                }
            ],
        })
        assert r_hoja.status_code == 200

        # 2. Consultar Cuentas Anuales Abreviadas (PyG)
        r_pyg = client.get("/hoja/6/cuentas-anuales-abreviadas")
        assert r_pyg.status_code == 200
        pyg = r_pyg.json()["cuentaPyGAbreviada"]

        assert pyg["ingresosExplotacion"] == 10000.0
        assert pyg["gastosExplotacion"] == 2000.0
        assert pyg["resultadoExplotacionEBITDA"] == 8000.0
        assert pyg["resultadoAntesImpuestosRCAI"] == 8000.0

        # 3. Estimar Impuesto sobre Sociedades al 25% con 500€ de pagos a cuenta (473)
        r_is = client.post("/hoja/6/impuesto-sociedades/estimacion", json={
            "tipoImpositivo": 25.0,
            "pagosFraccionados473": 500.0,
            "fecha": "2026-12-31",
        })
        assert r_is.status_code == 200
        data_is = r_is.json()

        assert data_is["resultadoAntesImpuestos"] == 8000.0
        assert data_is["cuotaImpuesto630"] == 2000.0  # 25% de 8.000
        assert data_is["pagosFraccionados473"] == 500.0
        assert data_is["cuotaDiferencial4752"] == 1500.0  # 2.000 - 500 = 1.500 pendiente de pago
        assert data_is["resultadoNetoEjercicio"] == 6000.0  # 8.000 - 2.000

        # 4. Verificar cuadre estricto del asiento contable
        asiento = data_is["asiento"]
        assert asiento["fecha"] == "2026-12-31"
        assert asiento["lineasDebe"][0]["cuenta"] == "630"
        assert asiento["lineasDebe"][0]["monto"] == 2000.0

        debe = sum(l["monto"] for l in asiento["lineasDebe"])
        haber = sum(l["monto"] for l in asiento["lineasHaber"])
        assert debe == haber == 2000.0
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig