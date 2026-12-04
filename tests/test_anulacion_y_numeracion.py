"""Pruebas de anulación de asientos (contra-asientos) y numeración correlativa no decreciente."""


def test_ultimo_num_asiento_se_inicializa_y_nunca_baja(client, crear_hoja, crear_asiento):
    # Guardar hoja con 3 asientos
    asientos = [crear_asiento(id=1), crear_asiento(id=2), crear_asiento(id=3)]
    r = client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", asientos))
    assert r.status_code == 200
    assert r.json()["hoja"]["ultimoNumAsiento"] == 3

    # Borrar el asiento 3 en el cliente enviando solo los asientos 1 y 2
    r_borrado = client.put(
        "/hoja/1",
        json={
            "id": 1,
            "nombre": "Hoja 1",
            "version": 1,
            "ultimoNumAsiento": 3,
            "asientos": [crear_asiento(id=1), crear_asiento(id=2)],
        },
    )
    assert r_borrado.status_code == 200
    assert r_borrado.json()["hoja"]["ultimoNumAsiento"] == 3

    # Verificar que el servidor nunca baja el contador aunque el cliente intente enviar uno menor
    r_baja = client.put(
        "/hoja/1",
        json={
            "id": 1,
            "nombre": "Hoja 1",
            "version": 2,
            "ultimoNumAsiento": 1,
            "asientos": [crear_asiento(id=1)],
        },
    )
    assert r_baja.status_code == 200
    assert r_baja.json()["hoja"]["ultimoNumAsiento"] == 3

    hoja = client.get("/hoja/1").json()
    assert hoja["ultimoNumAsiento"] == 3


def test_contra_asiento_anula_a_se_persiste_y_serializa(client, crear_hoja, crear_asiento):
    asiento_orig = crear_asiento(id=1, concepto="Venta mercaderías", debe=[("430", 121)], haber=[("700", 100), ("477", 21)])
    contra_asiento = crear_asiento(
        id=2,
        concepto="Anulación de asiento nº 1",
        debe=[("700", 100), ("477", 21)],
        haber=[("430", 121)],
    )
    contra_asiento["anulaA"] = 1

    r = client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [asiento_orig, contra_asiento]))
    assert r.status_code == 200

    hoja = client.get("/hoja/1").json()
    assert hoja["asientos"][0]["anulaA"] is None
    assert hoja["asientos"][1]["anulaA"] == 1


def test_anular_asiento_inexistente_en_la_hoja_falla(client, crear_hoja, crear_asiento):
    asiento = crear_asiento(id=1)
    asiento["anulaA"] = 999  # No existe

    r = client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [asiento]))
    assert r.status_code == 400
    assert "no existe en la hoja" in r.json()["detail"]


def test_asiento_no_puede_anularse_a_si_mismo(client, crear_hoja, crear_asiento):
    asiento = crear_asiento(id=1)
    asiento["anulaA"] = 1

    r = client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [asiento]))
    assert r.status_code == 400
    assert "no puede anularse a sí mismo" in r.json()["detail"]


def test_no_se_puede_anular_un_contra_asiento(client, crear_hoja, crear_asiento):
    a1 = crear_asiento(id=1)
    a2 = crear_asiento(id=2)
    a2["anulaA"] = 1
    a3 = crear_asiento(id=3)
    a3["anulaA"] = 2  # Intenta anular a a2, que es un contra-asiento

    r = client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [a1, a2, a3]))
    assert r.status_code == 400
    assert "porque es un contra-asiento" in r.json()["detail"]


def test_no_se_puede_anular_un_asiento_ya_anulado(client, crear_hoja, crear_asiento):
    a1 = crear_asiento(id=1)
    a2 = crear_asiento(id=2)
    a2["anulaA"] = 1
    a3 = crear_asiento(id=3)
    a3["anulaA"] = 1  # Intenta anular de nuevo a1

    r = client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [a1, a2, a3]))
    assert r.status_code == 400
    assert "ya ha sido anulado" in r.json()["detail"]


def test_guardar_asiento_unitario_valida_anulaciones(client, crear_hoja, crear_asiento):
    client.put("/hoja/1", json=crear_hoja(1, "Hoja 1", [crear_asiento(id=1)]))

    # Contra-asiento válido
    contra = crear_asiento(id=2, concepto="Anula 1", debe=[("400", 9680)], haber=[("600", 8000), ("472", 1680)])
    contra["anulaA"] = 1
    r_ok = client.post("/asiento/1", json=contra)
    assert r_ok.status_code == 200

    # Segundo contra-asiento sobre el mismo asiento 1 debe fallar
    otro = crear_asiento(id=3, concepto="Anula 1 de nuevo", debe=[("400", 9680)], haber=[("600", 8000), ("472", 1680)])
    otro["anulaA"] = 1
    r_err = client.post("/asiento/1", json=otro)
    assert r_err.status_code == 400
    assert "ya ha sido anulado" in r_err.json()["detail"]