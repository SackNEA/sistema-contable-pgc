"""
Tests para Sistema Antifraude Veri*Factu (RD 1007/2023 - Cadena inalterable de facturas con SHA-256).
"""
from decimal import Decimal
import main
from main import UsuarioDB, FacturaDB


def test_facturas_generan_cadena_sha256_y_detectan_manipulacion(client, Sesion):
    """Verifica que las facturas emitidas se encadenan por hash y que detecta si alguien altera la base de datos."""
    with Sesion() as s:
        u = s.get(UsuarioDB, 140)
        if not u:
            u = UsuarioDB(
                id=140,
                email="empresa_verifactu@test.com",
                nombre="Empresa Cumplimiento",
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
            usr = s.get(UsuarioDB, 140)
            s.expunge(usr)
            return usr

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    try:
        # 1. Crear empresa, cliente y hoja
        r_emp = client.post("/empresas", json={"nombre": "Empresa Verifactu SL"})
        assert r_emp.status_code == 201
        emp_id = r_emp.json()["id"]

        r_ter = client.post("/terceros", json={
            "tipo": "cliente",
            "nombre": "Cliente S.A.",
            "cifNif": "A12345678",
        }, headers={"X-Empresa-Id": str(emp_id)})
        assert r_ter.status_code == 201
        ter_id = r_ter.json()["tercero"]["id"]

        r_hoja = client.put("/hoja/9", json={"id": 9, "nombre": "Diario Facturas 2026", "asientos": []})
        assert r_hoja.status_code == 200

        # 2. Emitir Factura 1
        r_f1 = client.post("/hoja/9/facturas", json={
            "tipo": "emitida",
            "terceroId": ter_id,
            "numeroFactura": "FAC-2026-001",
            "fecha": "2026-02-01",
            "baseImponible": 1000.0,
            "tipoIva": 21.0,
            "asientoNum": 1,
        })
        assert r_f1.status_code == 201
        hash1 = r_f1.json()["factura"]["hashRegistro"]
        assert hash1 is not None
        assert len(hash1) == 64  # Longitud estándar SHA-256

        # 3. Emitir Factura 2 (debe encadenar con el hash de la Factura 1)
        r_f2 = client.post("/hoja/9/facturas", json={
            "tipo": "emitida",
            "terceroId": ter_id,
            "numeroFactura": "FAC-2026-002",
            "fecha": "2026-02-05",
            "baseImponible": 2000.0,
            "tipoIva": 21.0,
            "asientoNum": 2,
        })
        assert r_f2.status_code == 201
        hash_ant2 = r_f2.json()["factura"]["hashAnterior"]
        assert hash_ant2 == hash1  # Encadenamiento perfecto

        # 4. Verificar integridad de la cadena
        r_audit = client.get("/hoja/9/facturas/verificar-cadena")
        assert r_audit.status_code == 200
        data_audit = r_audit.json()
        assert data_audit["cadenaIntegra"] is True
        assert data_audit["estado"] == "CERTIFICADO_VALIDO"
        assert data_audit["numFacturasAuditadas"] == 2

        # 5. SIMULAR MANIPULACIÓN FRAUDULENTA EN LA BASE DE DATOS:
        #    Un atacante altera el total de la Factura 1 por detrás de 1.210€ a 500€
        with Sesion() as s:
            f_db = s.query(FacturaDB).filter(FacturaDB.numero_factura == "FAC-2026-001").first()
            f_db.total = Decimal("500.00")
            s.commit()

        # 6. La auditoría Veri*Factu debe detectar inmediatamente la alteración
        r_audit_hack = client.get("/hoja/9/facturas/verificar-cadena")
        assert r_audit_hack.status_code == 200
        data_hack = r_audit_hack.json()
        assert data_hack["cadenaIntegra"] is False
        assert data_hack["estado"] == "CADENA_ALTERADA"
        assert "Manipulación detectada" in data_hack["detalle"]
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig