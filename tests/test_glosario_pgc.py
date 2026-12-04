"""
Tests para Fase 11 Parte 6: Glosario interactivo oficial del PGC y funcionamiento contable.
"""


def test_glosario_pgc_devuelve_catalogo_completo(client):
    """El endpoint /pgc/glosario debe listar las cuentas oficiales del PGC con sus reglas contables."""
    r = client.get("/pgc/glosario")
    assert r.status_code == 200
    cuentas = r.json()
    assert len(cuentas) >= 15

    # Verificar que contiene cuentas clave del PGC
    codigos = [c["cuenta"] for c in cuentas]
    assert "430" in codigos
    assert "572" in codigos
    assert "681" in codigos
    assert "640" in codigos
    assert "4751" in codigos


def test_glosario_pgc_busqueda_filtrada(client):
    """Búsqueda por término o código devuelve las fichas correspondientes."""
    # Buscar por código exacto
    r_cta = client.get("/pgc/glosario?q=430")
    assert r_cta.status_code == 200
    lista_cta = r_cta.json()
    assert len(lista_cta) == 1
    assert lista_cta[0]["nombre"] == "Clientes"
    assert "Deudor" in lista_cta[0]["saldoNatural"]
    assert "seCarga" in lista_cta[0]
    assert "seAbona" in lista_cta[0]

    # Buscar por texto parcial
    r_txt = client.get("/pgc/glosario?q=amortizacion")
    assert r_txt.status_code == 200
    lista_txt = r_txt.json()
    assert len(lista_txt) >= 2  # Debe encontrar la 681 y la 281