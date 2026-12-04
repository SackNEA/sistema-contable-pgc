"""Validación de entrada: los importes llegan como floats de JS y deben acabar como Decimal exacto."""
from decimal import Decimal

import pytest
from pydantic import ValidationError

import main


def test_float_de_js_se_redondea_a_centimos():
    # 0.1 + 0.2 = 0.30000000000000004 en JavaScript
    assert main.LineaAsiento(cuenta="572", monto=0.1 + 0.2).monto == Decimal("0.30")


@pytest.mark.parametrize(
    "entrada, esperado",
    [
        (1.005, "1.01"),  # mitad hacia arriba, como aCentimos() del frontend
        (2.675, "2.68"),
        ("12.345", "12.35"),
        (0, "0.00"),
        (None, "0.00"),
        ("", "0.00"),
        (999999999999.99, "999999999999.99"),  # el máximo que admite NUMERIC(14,2)
    ],
)
def test_redondeo_half_up_a_dos_decimales(entrada, esperado):
    monto = main.LineaAsiento(cuenta="1", monto=entrada).monto
    assert monto == Decimal(esperado)
    assert isinstance(monto, Decimal)


@pytest.mark.parametrize("malo", [-0.01, -5, "abc", 1e15, 1_000_000_000_000.0])
def test_importes_invalidos_se_rechazan(malo):
    with pytest.raises(ValidationError):
        main.LineaAsiento(cuenta="1", monto=malo)


def test_cuenta_se_normaliza_y_tiene_limite():
    assert main.LineaAsiento(cuenta="  572  ", monto=1).cuenta == "572"
    assert main.LineaAsiento(cuenta=None, monto=1).cuenta == ""
    with pytest.raises(ValidationError):
        main.LineaAsiento(cuenta="1" * 13, monto=1)


def test_nombre_de_hoja_se_limpia_y_no_puede_quedar_vacio():
    assert main.HojaDiario(id=1, nombre="  Mi hoja ").nombre == "Mi hoja"
    with pytest.raises(ValidationError):
        main.HojaDiario(id=1, nombre="   ")
    with pytest.raises(ValidationError):
        main.HojaDiario(id=1, nombre="x" * 101)


def test_version_tiene_limites_y_es_opcional():
    assert main.HojaDiario(id=1, nombre="x").version is None
    assert main.HojaDiario(id=1, nombre="x", version=0).version == 0
    with pytest.raises(ValidationError):
        main.HojaDiario(id=1, nombre="x", version=-1)


def test_ids_deben_ser_positivos():
    with pytest.raises(ValidationError):
        main.HojaDiario(id=0, nombre="x")
    with pytest.raises(ValidationError):
        main.Asiento(id=0, fecha="2026-01-01")