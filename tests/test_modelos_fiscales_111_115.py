"""
Tests para Generador de Modelos Fiscales Trimestrales (Modelo 111 y Modelo 115 - AEAT).
"""
import main
from main import UsuarioDB


def test_modelos_fiscales_111_y_115_calculan_casillas_exactas(client, Sesion):
    """Verifica que clasifica nóminas (111 trabajo), profesionales (111 activ.) y alquileres (115)."""
    with Sesion() as s:
        u = s.get(UsuarioDB, 130)
        if not u:
            u = UsuarioDB(
                id=130,
                email="asesor_fiscal@test.com",
                nombre="Asesor Fiscal Pymes",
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
            usr = s.get(UsuarioDB, 130)
            s.expunge(usr)
            return usr

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # 1. Crear diario en el 1T de 2026 con 3 operaciones:
        #    a) Nómina: 640 (2.000€) y retención 4751 (300€) -> Modelo 111 Trabajo
        #    b) Abogado/Profesional: 623 (1.000€) y retención 4751 (150€) -> Modelo 111 Profesional
        #    c) Alquiler oficina: 621 (1.000€) y retención 4751 (190€) -> Modelo 115 Alquileres
        payload_hoja = {
            "id": 8,
            "nombre": "Diario Fiscal 1T 2026",
            "asientos": [
                {
                    "id": 1,
                    "fecha": "2026-01-31",
                    "concepto": "Nómina trabajador enero",
                    "lineasDebe": [
                        {"cuenta": "640", "monto": 2000.0},
                        {"cuenta": "649", "monto": 600.0},
                    ],
                    "lineasHaber": [
                        {"cuenta": "4751", "monto": 300.0},
                        {"cuenta": "476", "monto": 727.0},
                        {"cuenta": "572", "monto": 1573.0},
                    ],
                },
                {
                    "id": 2,
                    "fecha": "2026-02-15",
                    "concepto": "Minuta asesoría jurídica",
                    "lineasDebe": [
                        {"cuenta": "623", "monto": 1000.0},
                        {"cuenta": "472", "monto": 210.0},
                    ],
                    "lineasHaber": [
                        {"cuenta": "4751", "monto": 150.0},
                        {"cuenta": "410", "monto": 1060.0},
                    ],
                },
                {
                    "id": 3,
                    "fecha": "2026-03-05",
                    "concepto": "Alquiler mensual local",
                    "lineasDebe": [
                        {"cuenta": "621", "monto": 1000.0},
                        {"cuenta": "472", "monto": 210.0},
                    ],
                    "lineasHaber": [
                        {"cuenta": "4751", "monto": 190.0},
                        {"cuenta": "572", "monto": 1020.0},
                    ],
                }
            ],
        }
        r_hoja = client.put("/hoja/8", json=payload_hoja)
        assert r_hoja.status_code == 200

        # 2. Consultar liquidación fiscal para el 1T (Enero - Marzo)
        r_fiscal = client.get("/hoja/8/fiscal/modelos-trimestrales?trimestre=1&anio=2026")
        assert r_fiscal.status_code == 200
        data = r_fiscal.json()

        # Comprobar Modelo 111 (Nóminas + Profesionales)
        m111 = data["modelo111"]
        assert m111["trimestre"] == 1
        assert m111["rendimientosTrabajo"]["numPerceptores"] == 1
        assert m111["rendimientosTrabajo"]["importePercepciones"] == 2000.0
        assert m111["rendimientosTrabajo"]["importeRetenciones"] == 300.0

        assert m111["rendimientosProfesionales"]["numPerceptores"] == 1
        assert m111["rendimientosProfesionales"]["importePercepciones"] == 1000.0
        assert m111["rendimientosProfesionales"]["importeRetenciones"] == 150.0

        assert m111["totalAIngresarCasilla30"] == 450.0  # 300€ + 150€

        # Comprobar Modelo 115 (Alquileres)
        m115 = data["modelo115"]
        assert m115["trimestre"] == 1
        assert m115["numPerceptoresCasilla01"] == 1
        assert m115["baseRetencionesCasilla02"] == 1000.0
        assert m115["retencionesPracticadasCasilla03"] == 190.0
        assert m115["totalAIngresarCasilla05"] == 190.0

        # 3. Comprobar que en el 2T (sin movimientos) todo sale a cero
        r_t2 = client.get("/hoja/8/fiscal/modelos-trimestrales?trimestre=2&anio=2026")
        assert r_t2.status_code == 200
        assert r_t2.json()["modelo111"]["totalAIngresarCasilla30"] == 0.0
        assert r_t2.json()["modelo115"]["totalAIngresarCasilla05"] == 0.0
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig