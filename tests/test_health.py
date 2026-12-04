"""
Tests para Fase 9 Parte 4: Healthcheck y disponibilidad de base de datos.
"""


def test_healthcheck_responde_ok_y_valida_base_de_datos(client):
    """El endpoint /health debe responder 200 y confirmar conexión con la base de datos."""
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()

    assert data["status"] == "ok"
    assert data["app"] == "Classic Apunte"
    assert data["database"] == "connected"
    assert "timestamp" in data