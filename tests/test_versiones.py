"""Control de versiones por hoja y regla de conflictos: la copia local garantiza cero pérdida de datos."""


def put(client, payload):
    return client.put(f"/hoja/{payload['id']}", json=payload)


def test_alta_es_version_1_y_cada_cambio_suma_uno(client, hoja_con):
    r1 = put(client, hoja_con("A")).json()
    assert (r1["resultado"], r1["hoja"]["version"]) == ("creada", 1)

    r2 = put(client, hoja_con("B", version=1)).json()
    assert (r2["resultado"], r2["hoja"]["version"]) == ("actualizada", 2)

    r3 = put(client, hoja_con("C", version=2)).json()
    assert (r3["resultado"], r3["hoja"]["version"]) == ("actualizada", 3)
    assert r3["copia"] is None


def test_reenviar_lo_mismo_no_sube_la_version(client, hoja_con):
    put(client, hoja_con("A"))
    r = put(client, hoja_con("A")).json()
    assert (r["resultado"], r["hoja"]["version"]) == ("sin_cambios", 1)


def test_reintento_tras_respuesta_perdida_no_genera_conflicto(client, hoja_con):
    put(client, hoja_con("A"))
    put(client, hoja_con("B", version=1))  # llega al servidor (v2) pero la respuesta se pierde
    r = put(client, hoja_con("B", version=1)).json()  # la cola offline reintenta la misma petición

    assert (r["resultado"], r["hoja"]["version"]) == ("sin_cambios", 2)
    assert len(client.get("/estado").json()["hojas"]) == 1  # sin copias espurias


def test_sin_version_gana_el_ultimo_en_escribir(client, hoja_con):
    # Compatibilidad con el frontend anterior, que aún no envía `version`
    put(client, hoja_con("A"))
    r = put(client, hoja_con("B")).json()

    assert (r["resultado"], r["hoja"]["version"]) == ("actualizada", 2)
    assert len(client.get("/estado").json()["hojas"]) == 1


def test_conflicto_guarda_copia_local_y_respeta_la_version_del_servidor(client, hoja_con):
    put(client, hoja_con("A"))
    put(client, hoja_con("editado en el móvil", version=1))  # el servidor pasa a v2
    r = put(client, hoja_con("editado en el portátil", version=1)).json()  # el portátil seguía en v1

    assert r["resultado"] == "copia_local"
    assert r["hoja"]["id"] == 1 and r["hoja"]["version"] == 2
    assert r["copia"]["nombre"] == "Hoja 1 (copia local)"
    assert r["copia"]["id"] == 2 and r["copia"]["version"] == 1

    original = client.get("/hoja/1").json()
    copia = client.get("/hoja/2").json()
    assert original["asientos"][0]["concepto"] == "editado en el móvil"  # intacta
    assert copia["asientos"][0]["concepto"] == "editado en el portátil"  # nada se pierde
    assert copia["nombre"] == "Hoja 1 (copia local)"


def test_el_conflicto_no_toca_la_hoja_original(client, hoja_con):
    put(client, hoja_con("A"))
    put(client, hoja_con("B", version=1))
    antes = client.get("/hoja/1").json()

    put(client, hoja_con("C", version=1))

    assert client.get("/hoja/1").json() == antes  # mismo contenido, versión y fecha


def test_copias_sucesivas_tienen_nombre_unico(client, hoja_con):
    put(client, hoja_con("A"))
    put(client, hoja_con("B", version=1))

    n1 = put(client, hoja_con("X", version=1)).json()["copia"]["nombre"]
    n2 = put(client, hoja_con("Y", version=1)).json()["copia"]["nombre"]

    assert n1 == "Hoja 1 (copia local)"
    assert n2 == "Hoja 1 (copia local 2)"


def test_el_nombre_de_la_copia_nunca_supera_100_caracteres(client, hoja_con):
    nombre = "N" * 100
    put(client, hoja_con("A", nombre=nombre))
    put(client, hoja_con("B", nombre=nombre, version=1))

    copia = put(client, hoja_con("C", nombre=nombre, version=1)).json()["copia"]

    assert len(copia["nombre"]) <= 100
    assert copia["nombre"].endswith(" (copia local)")


def test_una_version_adelantada_tambien_se_trata_como_conflicto(client, hoja_con):
    put(client, hoja_con("A"))
    r = put(client, hoja_con("B", version=7)).json()  # el servidor nunca llegó a v7

    assert r["resultado"] == "copia_local"
    assert client.get("/hoja/1").json()["asientos"][0]["concepto"] == "A"


def test_hoja_borrada_desde_otro_dispositivo_se_recrea_sin_perder_datos(client, hoja_con):
    put(client, hoja_con("A"))
    client.delete("/hoja/1")

    r = put(client, hoja_con("B", version=3)).json()

    assert (r["resultado"], r["hoja"]["version"]) == ("creada", 1)
    assert client.get("/hoja/1").json()["asientos"][0]["concepto"] == "B"


def test_renombrar_la_hoja_cuenta_como_cambio(client, hoja_con):
    put(client, hoja_con("A"))
    r = put(client, hoja_con("A", version=1, nombre="Ejercicio 2026")).json()

    assert r["resultado"] == "actualizada"
    assert r["hoja"]["nombre"] == "Ejercicio 2026" and r["hoja"]["version"] == 2


def test_actualizada_en_solo_avanza_cuando_hay_cambios_reales(client, hoja_con):
    t1 = put(client, hoja_con("A")).json()["hoja"]["actualizadaEn"]
    t_igual = put(client, hoja_con("A")).json()["hoja"]["actualizadaEn"]
    t2 = put(client, hoja_con("B", version=1)).json()["hoja"]["actualizadaEn"]

    assert t_igual == t1
    assert t2 > t1
    assert t2.endswith("Z")


def test_las_versiones_son_independientes_por_hoja(client, hoja_con):
    put(client, hoja_con("A", id=1))
    put(client, hoja_con("B", id=2, nombre="Hoja 2"))
    put(client, hoja_con("A2", id=1, version=1))

    assert client.get("/hoja/1").json()["version"] == 2
    assert client.get("/hoja/2").json()["version"] == 1