"""
Tests para Fase 9 Parte 4: Healthcheck y disponibilidad de base de datos.
"""
import app.db as modulo_db
import main


def test_healthcheck_responde_ok_y_valida_base_de_datos(client):
    """El endpoint /health debe responder 200 y confirmar conexión con la base de datos."""
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()

    assert data["status"] == "ok"
    assert data["app"] == "Classic Apunte"
    assert data["database"] == "connected"
    assert "timestamp" in data


def test_ping_responde_ok_sin_consultar_la_base_de_datos(client):
    """El endpoint /ping responde {"ok": true} sin tocar la base de datos.

    Lo usa el HEALTHCHECK de Docker: si consultara la base de datos, un
    arranque lento de PostgreSQL reiniciaría el contenedor en bucle.
    """
    class _SesionQueFalla:
        def execute(self, *args, **kwargs):
            raise AssertionError("/ping no debe consultar la base de datos")

    def _get_session_roto():
        yield _SesionQueFalla()

    original = main.app.dependency_overrides.get(modulo_db.get_session)
    main.app.dependency_overrides[modulo_db.get_session] = _get_session_roto
    try:
        r = client.get("/ping")
    finally:
        if original is None:
            main.app.dependency_overrides.pop(modulo_db.get_session, None)
        else:
            main.app.dependency_overrides[modulo_db.get_session] = original

    assert r.status_code == 200
    assert r.json() == {"ok": True}
