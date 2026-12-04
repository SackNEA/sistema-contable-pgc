"""Varios dispositivos sincronizando a la vez: la comprobación de versión debe ser atómica."""
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

import main


def test_puts_simultaneos_con_la_misma_version_solo_uno_gana(client, hoja_con):
    N = 8
    client.put("/hoja/1", json=hoja_con("base"))

    def enviar(i):
        # Cada hilo = un dispositivo distinto que partía de la versión 1 con su propio cambio
        return TestClient(main.app).put("/hoja/1", json=hoja_con(f"cambio {i}", version=1)).json()

    with ThreadPoolExecutor(max_workers=N) as pool:
        respuestas = list(pool.map(enviar, range(N)))

    resultados = [r["resultado"] for r in respuestas]
    assert resultados.count("actualizada") == 1
    assert resultados.count("copia_local") == N - 1

    hojas = client.get("/estado").json()["hojas"]
    assert len(hojas) == N  # la original + una copia por cada perdedor: nada se pierde
    assert len({h["nombre"] for h in hojas}) == N  # nombres de copia únicos
    assert len({h["id"] for h in hojas}) == N  # ids únicos
    assert next(h for h in hojas if h["id"] == 1)["version"] == 2  # solo subió una vez

    conceptos = {h["asientos"][0]["concepto"] for h in hojas}
    assert conceptos == {f"cambio {i}" for i in range(N)}  # los N cambios siguen guardados


def test_hojas_distintas_en_paralelo_no_se_pisan(client, hoja_con):
    N = 6

    def enviar(i):
        hoja_id = i + 1
        return TestClient(main.app).put(
            f"/hoja/{hoja_id}", json=hoja_con(f"hoja {hoja_id}", id=hoja_id, nombre=f"Hoja {hoja_id}")
        ).status_code

    with ThreadPoolExecutor(max_workers=N) as pool:
        codigos = list(pool.map(enviar, range(N)))

    assert codigos == [200] * N
    hojas = client.get("/estado").json()["hojas"]
    assert [h["id"] for h in hojas] == list(range(1, N + 1))
    assert all(h["version"] == 1 for h in hojas)