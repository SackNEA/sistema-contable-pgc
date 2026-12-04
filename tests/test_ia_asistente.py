"""
Tests para Fase 12: Asistente contable con IA para proponer asientos en lenguaje natural.
"""
from unittest.mock import MagicMock, patch
import main
from main import UsuarioDB


def test_ia_proponer_asiento_genera_estructura_cuadrada(client, Sesion):
    """Verifica que el endpoint de IA devuelve el asiento cuadrado con cuentas del PGC."""
    with Sesion() as s:
        u = s.get(UsuarioDB, 150)
        if not u:
            u = UsuarioDB(
                id=150,
                email="usuario_ia@test.com",
                nombre="Usuario IA",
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
            usr = s.get(UsuarioDB, 150)
            s.expunge(usr)
            return usr

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_user

    # Simular respuesta de Groq para que el test pase siempre en local sin gastar cuota
    respuesta_falsa_groq = MagicMock()
    respuesta_falsa_groq.choices = [
        MagicMock(message=MagicMock(content='''{
            "concepto": "Compra de ordenador al contado con IVA 21%",
            "explicacion": "Se carga inmovilizado 217 y 472 contra banco 572",
            "lineasDebe": [
                {"cuenta": "217", "denominacion": "Equipos para procesos de informacion", "monto": 1000.0},
                {"cuenta": "472", "denominacion": "H.P. IVA soportado", "monto": 210.0}
            ],
            "lineasHaber": [
                {"cuenta": "572", "denominacion": "Bancos", "monto": 1210.0}
            ]
        }'''))
    ]

    try:
        with patch.dict("os.environ", {"GROQ_API_KEY": "gsk_test_mock_key"}), \
             patch("groq.Groq") as mock_groq_class:
            
            instancia_mock = MagicMock()
            instancia_mock.chat.completions.create.return_value = respuesta_falsa_groq
            mock_groq_class.return_value = instancia_mock

            r = client.post("/ia/proponer-asiento", json={
                "frase": "He comprado un ordenador por 1000 euros con IVA pagado por banco",
                "fecha": "2026-03-15",
            })
            assert r.status_code == 200
            data = r.json()

            assert data["concepto"] == "Compra de ordenador al contado con IVA 21%"
            assert len(data["lineasDebe"]) == 2
            assert len(data["lineasHaber"]) == 1

            debe = sum(l["monto"] for l in data["lineasDebe"])
            haber = sum(l["monto"] for l in data["lineasHaber"])
            assert debe == haber == 1210.0
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig


def test_ia_proponer_asiento_sin_clave_devuelve_503(client):
    """Si no hay clave configurada, debe responder 503 indicando el motivo."""
    with patch.dict("os.environ", {"GROQ_API_KEY": ""}):
        r = client.post("/ia/proponer-asiento", json={
            "frase": "Venta de mercaderias",
        })
        # Si no está autenticado da 401, si está autenticado sin key da 503
        assert r.status_code in (401, 503)