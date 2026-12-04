"""
Tests para Fase 10 Parte 7: Control presupuestario y desviaciones (Presupuesto vs Real).
"""
import main
from main import UsuarioDB


def test_control_presupuestario_calcula_desviaciones_favorable_y_desfavorable(client, Sesion):
    """Prueba que detecta superávit favorable en ventas (700) y sobrecoste desfavorable en publicidad (627)."""
    with Sesion() as s:
        u = s.get(UsuarioDB, 100)
        if not u:
            u = UsuarioDB(
                id=100,
                email="controller@test.com",
                nombre="Controller Financiero",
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
            usr = s.get(UsuarioDB, 100)
            s.expunge(usr)
            return usr

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # 1. Crear empresa
        r_emp = client.post("/empresas", json={"nombre": "Empresa Control Gestion"})
        assert r_emp.status_code == 201
        emp_id = r_emp.json()["id"]

        # 2. Fijar presupuesto para 2026:
        #    - Ventas 700: 50.000 € presupuestados
        #    - Publicidad 627: 5.000 € presupuestados
        r_p1 = client.post("/presupuestos", json={
            "anio": 2026,
            "cuenta": "700",
            "descripcion": "Ventas anuales presupuestadas",
            "importePresupuestado": 50000.0,
        }, headers={"X-Empresa-Id": str(emp_id)})
        assert r_p1.status_code == 201

        r_p2 = client.post("/presupuestos", json={
            "anio": 2026,
            "cuenta": "627",
            "descripcion": "Gastos marketing y publicidad",
            "importePresupuestado": 5000.0,
        }, headers={"X-Empresa-Id": str(emp_id)})
        assert r_p2.status_code == 201

        # 3. Crear diario real con:
        #    - Ventas reales: 60.000 € (+10.000 € de superávit -> FAVORABLE)
        #    - Publicidad real: 6.000 € (+1.000 € de sobrecoste -> DESFAVORABLE)
        r_hoja = client.put("/hoja/7", json={
            "id": 7,
            "nombre": "Diario 2026 Real",
            "asientos": [
                {
                    "id": 1,
                    "fecha": "2026-05-10",
                    "concepto": "Ventas acumuladas",
                    "lineasDebe": [{"cuenta": "430", "monto": 60000.0}],
                    "lineasHaber": [{"cuenta": "700", "monto": 60000.0}],
                },
                {
                    "id": 2,
                    "fecha": "2026-06-15",
                    "concepto": "Campañas de Google y Meta",
                    "lineasDebe": [{"cuenta": "627", "monto": 6000.0}],
                    "lineasHaber": [{"cuenta": "572", "monto": 6000.0}],
                }
            ],
        })
        assert r_hoja.status_code == 200

        # 4. Consultar Comparativa Presupuesto vs Real
        r_comp = client.get("/hoja/7/presupuestos/comparativa?anio=2026", headers={"X-Empresa-Id": str(emp_id)})
        assert r_comp.status_code == 200
        data = r_comp.json()

        partidas = data["comparativa"]
        assert len(partidas) == 2

        # Partida 627 (Publicidad): 5.000 presup vs 6.000 real -> Desviación +1.000€ (+20%) DESFAVORABLE
        p_gas = [p for p in partidas if p["cuenta"] == "627"][0]
        assert p_gas["presupuestado"] == 5000.0
        assert p_gas["real"] == 6000.0
        assert p_gas["desviacionEuros"] == 1000.0
        assert p_gas["desviacionPorcentaje"] == 20.0
        assert p_gas["estado"] == "desfavorable"

        # Partida 700 (Ventas): 50.000 presup vs 60.000 real -> Desviación +10.000€ (+20%) FAVORABLE
        p_ing = [p for p in partidas if p["cuenta"] == "700"][0]
        assert p_ing["presupuestado"] == 50000.0
        assert p_ing["real"] == 60000.0
        assert p_ing["desviacionEuros"] == 10000.0
        assert p_ing["desviacionPorcentaje"] == 20.0
        assert p_ing["estado"] == "favorable"
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig