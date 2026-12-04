"""POST /asiento/{hoja_id}: endpoint obsoleto que se conserva como base del futuro «contabilizar»."""


def test_guardar_asiento_cuadrado_lo_anade_y_sube_la_version(client, crear_hoja, crear_asiento):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))

    r = client.post("/asiento/1", json=crear_asiento(id=5))

    assert r.status_code == 200
    assert r.json()["asiento"]["id"] == 5
    hoja = client.get("/hoja/1").json()
    assert [a["id"] for a in hoja["asientos"]] == [5]
    assert hoja["version"] == 2


def test_reenviar_un_asiento_lo_reemplaza_y_conserva_su_posicion(client, crear_hoja, crear_asiento):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    client.post("/asiento/1", json=crear_asiento(id=5, concepto="uno"))
    client.post("/asiento/1", json=crear_asiento(id=6, concepto="otro"))
    client.post("/asiento/1", json=crear_asiento(id=5, concepto="uno editado"))

    asientos = client.get("/hoja/1").json()["asientos"]

    assert [(a["id"], a["concepto"]) for a in asientos] == [(5, "uno editado"), (6, "otro")]


def test_asiento_descuadrado_da_400_y_no_modifica_la_hoja(client, crear_hoja, crear_asiento):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1"))
    descuadrado = crear_asiento(id=1, debe=[("600", 100)], haber=[("400", 90)])

    r = client.post("/asiento/1", json=descuadrado)

    assert r.status_code == 400
    assert "descuadrado" in r.json()["detail"]
    hoja = client.get("/hoja/1").json()
    assert hoja["asientos"] == [] and hoja["version"] == 1


def test_asiento_en_hoja_inexistente_da_404(client, crear_asiento):
    assert client.post("/asiento/99", json=crear_asiento()).status_code == 404
