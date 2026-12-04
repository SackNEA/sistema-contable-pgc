"""Pruebas de casos límite: inyecciones, formatos de fecha, frontera NUMERIC(14,2), redondeos y límites Pydantic."""
from decimal import Decimal


def test_inyeccion_html_script_y_emojis_unicode(client, crear_hoja, crear_asiento):
    """Inyección de scripts, etiquetas HTML y emojis Unicode en nombre de hoja y concepto."""
    nombre_con_inyeccion = 'Hoja <script>alert("xss")</script> 📊🚀'
    concepto_con_inyeccion = 'Factura <b>#123</b> & "escapes" <img src=x onerror=alert(1)> 🧾'
    
    asiento = crear_asiento(id=1, concepto=concepto_con_inyeccion)
    payload = crear_hoja(1, nombre=nombre_con_inyeccion, asientos=[asiento])

    r = client.put("/hoja/1", json=payload)
    assert r.status_code == 200

    hoja = client.get("/hoja/1").json()
    assert hoja["nombre"] == nombre_con_inyeccion
    assert hoja["asientos"][0]["concepto"] == concepto_con_inyeccion


def test_formatos_de_fecha_limites_y_validacion(client, crear_hoja, crear_asiento):
    """Formatos de fecha alternativos de hasta 10 caracteres y rechazo de cadenas que superan el límite."""
    # El modelo tolera borradores de hasta 10 caracteres (ej. DD-MM-YYYY o YYYY/MM/DD)
    asiento_guiones = crear_asiento(id=1, fecha="15-01-2026")
    asiento_barras = crear_asiento(id=2, fecha="2026/01/15")
    r_ok = client.put("/hoja/1", json=crear_hoja(1, "Fechas Borrador", [asiento_guiones, asiento_barras]))
    assert r_ok.status_code == 200

    hoja = client.get("/hoja/1").json()
    assert hoja["asientos"][0]["fecha"] == "15-01-2026"
    assert hoja["asientos"][1]["fecha"] == "2026/01/15"

    # Si excede max_length=10 (por ejemplo un timestamp ISO completo), Pydantic responde 422
    asiento_excedido = crear_asiento(id=3, fecha="2026-01-15T00:00:00Z")
    r_err = client.put("/hoja/1", json=crear_hoja(1, "Fecha Excesiva", [asiento_excedido]))
    assert r_err.status_code == 422


def test_limite_superior_exacto_numeric_14_2(client, crear_hoja, crear_asiento):
    """Límite superior exacto de NUMERIC(14,2) (999.999.999.999,99) y rechazo por overflow de dígitos."""
    max_monto = 999999999999.99
    asiento = crear_asiento(
        id=1,
        debe=[("572", max_monto)],
        haber=[("100", max_monto)],
    )
    r = client.put("/hoja/1", json=crear_hoja(1, "Limite Superior", [asiento]))
    assert r.status_code == 200

    hoja = client.get("/hoja/1").json()
    assert Decimal(str(hoja["asientos"][0]["lineasDebe"][0]["monto"])) == Decimal("999999999999.99")
    assert Decimal(str(hoja["asientos"][0]["lineasHaber"][0]["monto"])) == Decimal("999999999999.99")

    # Superar los 14 dígitos totales (13 enteros + 2 decimales = 15 dígitos) produce 422
    asiento_desborde = crear_asiento(
        id=2,
        debe=[("572", 1000000000000.00)],
        haber=[("100", 1000000000000.00)],
    )
    r_desborde = client.put("/hoja/1", json=crear_hoja(1, "Desborde", [asiento_desborde]))
    assert r_desborde.status_code == 422


def test_redondeo_half_up_frontera_multidecimal(client, crear_hoja, crear_asiento):
    """Consistencia del redondeo ROUND_HALF_UP ante entradas con más de dos decimales en valores frontera."""
    # 10.005 -> 10.01  |  10.0049 -> 10.00
    # 2.675  -> 2.68   |  2.6749  -> 2.67
    asiento = crear_asiento(
        id=1,
        debe=[
            ("600", 10.005),
            ("601", 10.0049),
            ("602", 2.675),
            ("603", 2.6749),
        ],
        haber=[
            ("400", 25.36),
        ],
    )
    r = client.put("/hoja/1", json=crear_hoja(1, "Redondeo Frontera", [asiento]))
    assert r.status_code == 200

    lineas = client.get("/hoja/1").json()["asientos"][0]["lineasDebe"]
    assert Decimal(str(lineas[0]["monto"])) == Decimal("10.01")
    assert Decimal(str(lineas[1]["monto"])) == Decimal("10.00")
    assert Decimal(str(lineas[2]["monto"])) == Decimal("2.68")
    assert Decimal(str(lineas[3]["monto"])) == Decimal("2.67")


def test_id_hoja_gigante_y_fuera_de_rango(client, crear_hoja):
    """Manejo de identificadores enteros grandes y rechazo de IDs no permitidos por validación (ge=1)."""
    # Entero grande positivo de 32/64 bits persistido correctamente
    id_grande = 2147483647
    r_ok = client.put(f"/hoja/{id_grande}", json=crear_hoja(id=id_grande, nombre="Hoja ID Grande"))
    assert r_ok.status_code == 200
    assert client.get(f"/hoja/{id_grande}").json()["id"] == id_grande

    # IDs menores que 1 violan la restricción ge=1 de Pydantic y devuelven 422
    r_cero = client.put("/hoja/0", json=crear_hoja(id=0, nombre="ID Cero"))
    assert r_cero.status_code == 422

    r_negativo = client.put("/hoja/-1", json=crear_hoja(id=-1, nombre="ID Negativo"))
    assert r_negativo.status_code == 422


def test_arreglo_asientos_extremadamente_largo(client, crear_hoja, crear_asiento):
    """Respuesta de Pydantic al superar el límite máximo configurado de asientos por hoja (max_length=5000)."""
    # Enviar 5001 asientos debe ser rechazado inmediatamente con 422 sin sobrecargar la base de datos
    asientos_limite = [crear_asiento(id=i) for i in range(1, 5002)]
    payload = crear_hoja(1, "Hoja Sobrecargada", asientos=asientos_limite)

    r = client.put("/hoja/1", json=payload)
    assert r.status_code == 422
    detalles = r.json()["detail"]
    assert any("asientos" in str(err.get("loc", [])) for err in detalles)