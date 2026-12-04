"""
Tests para Fase 10 Parte 4: Asistente de Fin de Ejercicio (Existencias 300/610, Periodificación 480 y Deterioros 694/490).
"""
import main
from main import UsuarioDB


def test_asistente_cierre_existencias_periodificacion_y_deterioro(client, Sesion):
    """Verifica los 3 asistentes de cierre contable según el PGC."""
    with Sesion() as s:
        u = s.get(UsuarioDB, 97)
        if not u:
            u = UsuarioDB(
                id=97,
                email="cierre_contable@test.com",
                nombre="Auditor de Cierre",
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
            usr = s.get(UsuarioDB, 97)
            s.expunge(usr)
            return usr

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # Crear hoja
        r_hoja = client.put("/hoja/4", json={"id": 4, "nombre": "Diario Cierre 2026", "asientos": []})
        assert r_hoja.status_code == 200

        # 1. Regularización de existencias: Stock inicial 5.000€, Stock final 8.000€
        r_ex = client.post("/hoja/4/ajustes-cierre/existencias", json={
            "existenciasIniciales": 5000.0,
            "existenciasFinales": 8000.0,
            "cuentaExistencias": "300",
            "cuentaVariacion": "610",
        })
        assert r_ex.status_code == 200
        data_ex = r_ex.json()
        assert data_ex["impactoEnResultado"] == 3000.0  # Ganancia neta de stock +3000
        assert len(data_ex["asientos"]) == 2
        # Asiento 1: anula 5.000 (610 a 300)
        assert data_ex["asientos"][0]["lineasDebe"][0]["cuenta"] == "610"
        assert data_ex["asientos"][0]["lineasHaber"][0]["cuenta"] == "300"
        # Asiento 2: reconoce 8.000 (300 a 610)
        assert data_ex["asientos"][1]["lineasDebe"][0]["cuenta"] == "300"
        assert data_ex["asientos"][1]["lineasHaber"][0]["cuenta"] == "610"

        # 2. Periodificación de seguro anual de 1.200€ pagado en octubre (9 meses corresponden al 2027)
        r_per = client.post("/hoja/4/ajustes-cierre/periodificacion", json={
            "importeGastoTotal": 1200.0,
            "mesesTotales": 12,
            "mesesSiguienteAnio": 9,
            "cuentaGasto": "625",
            "cuentaPeriodificacion": "480",
        })
        assert r_per.status_code == 200
        data_per = r_per.json()
        assert data_per["importePeriodificado"] == 900.0  # 1200 * 9 / 12
        assert data_per["asiento"]["lineasDebe"][0]["cuenta"] == "480"
        assert data_per["asiento"]["lineasHaber"][0]["cuenta"] == "625"

        # 3. Deterioro por cliente insolvente de 400€ (694 a 490)
        r_det = client.post("/hoja/4/ajustes-cierre/deterioro", json={
            "importe": 400.0,
            "clienteSubcuenta": "4300001",
            "cuentaGastoDeterioro": "694",
            "cuentaCorrectora": "490",
        })
        assert r_det.status_code == 200
        data_det = r_det.json()
        assert data_det["importeDeterioro"] == 400.0
        assert data_det["asiento"]["lineasDebe"][0]["cuenta"] == "694"
        assert data_det["asiento"]["lineasHaber"][0]["cuenta"] == "490"
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig