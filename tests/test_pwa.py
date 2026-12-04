"""
Tests para Fase 9 Parte 6: Servir manifiesto y service worker de la PWA.
"""


def test_manifest_pwa_responde_correctamente(client):
    r = client.get("/manifest.json")
    assert r.status_code == 200
    data = r.json()
    assert data["short_name"] == "Classic Apunte"
    assert data["display"] == "standalone"
    assert data["start_url"] == "/"


def test_service_worker_responde_correctamente(client):
    r = client.get("/sw.js")
    assert r.status_code == 200
    assert "javascript" in r.headers.get("content-type", "")