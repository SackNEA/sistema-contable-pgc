"""
Tests para Fase 10 Parte 3: Conciliación bancaria (Extracto bancario vs Cuenta 572).
"""
import main
from main import UsuarioDB


def test_conciliacion_bancaria_detecta_casados_y_sugiere_cuenta_626(client, Sesion):
    """Prueba que casa un cobro de cliente y detecta una comisión bancaria sugiriendo la 626."""
    with Sesion() as s:
        u = s.get(UsuarioDB, 96)
        if not u:
            u = UsuarioDB(
                id=96,
                email="tesorero@test.com",
                nombre="Tesorero Empresa",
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
            usr = s.get(UsuarioDB, 96)
            s.expunge(usr)
            return usr

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # 1. Crear hoja de diario con 1 apunte de banco ya registrado: Cobro de cliente 1.000 € (572 al Debe)
        payload_hoja = {
            "id": 3,
            "nombre": "Diario Banco",
            "asientos": [
                {
                    "id": 1,
                    "fecha": "2026-02-10",
                    "concepto": "Cobro de factura cliente",
                    "lineasDebe": [{"cuenta": "572", "monto": 1000.0}],
                    "lineasHaber": [{"cuenta": "430", "monto": 1000.0}],
                }
            ],
        }
        r_hoja = client.put("/hoja/3", json=payload_hoja)
        assert r_hoja.status_code == 200

        # 2. Enviamos el extracto del banco con 2 movimientos:
        #    a) El cobro de 1.000 € (debe casar como conciliado)
        #    b) Una comisión bancaria de -18 € (debe quedar pendiente y sugerir la 626)
        payload_banco = {
            "cuentaBancaria": "572",
            "movimientos": [
                {"fecha": "2026-02-10", "concepto": "Transferencia recibida Cliente X", "importe": 1000.0},
                {"fecha": "2026-02-12", "concepto": "Comisión mantenimiento cuenta", "importe": -18.0},
            ],
        }
        r = client.post("/hoja/3/conciliacion/analizar", json=payload_banco)
        assert r.status_code == 200
        data = r.json()

        # Resumen de saldos
        resumen = data["resumen"]
        assert resumen["saldoContable572"] == 1000.0
        assert resumen["saldoBancoExtracto"] == 982.0  # 1000 - 18
        assert resumen["diferencia"] == -18.0
        assert resumen["estaCuadrado"] is False

        # 1 movimiento conciliado
        assert len(data["conciliados"]) == 1
        assert data["conciliados"][0]["importe"] == 1000.0

        # 1 movimiento pendiente en contabilidad con sugerencia de la cuenta 626
        pendientes = data["pendientesEnDiario"]
        assert len(pendientes) == 1
        assert pendientes[0]["importe"] == -18.0
        assert pendientes[0]["cuentaSugerida"] == "626"
        assert pendientes[0]["asientoSugerido"]["lineasDebe"][0]["cuenta"] == "626"
        assert pendientes[0]["asientoSugerido"]["lineasHaber"][0]["cuenta"] == "572"
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig