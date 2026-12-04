#!/usr/bin/env python3
"""Regenera los snapshots del contrato de API (Fase R0).

Uso:

    py -3 scripts/actualizar_snapshot.py

Fuerza un SQLite temporal y variables de entorno de desarrollo antes de
importar ``main``, de modo que nunca toca la base de datos real ni el ``.env``
del desarrollador. No arranca el servidor ni ejecuta el lifespan.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIR_CONTRATO = RAIZ / "tests" / "contrato"


def _preparar_entorno() -> None:
    base_temporal = Path(tempfile.mkdtemp(prefix="contrato_"))
    os.environ["DATABASE_URL"] = "sqlite:///" + (base_temporal / "snapshot.db").as_posix()
    os.environ["ENVIRONMENT"] = "development"
    os.environ["ALLOWED_ORIGINS"] = "*"
    os.environ["SECRET_KEY"] = "clave-solo-para-snapshot-" + "0" * 32
    # Duración del token de sesión en minutos.
    os.environ["TOKEN_MINUTOS"] = "60"  # nosec B105


def main() -> int:
    _preparar_entorno()

    sys.path.insert(0, str(RAIZ))
    sys.path.insert(0, str(RAIZ / "tests"))

    from contrato_utils import construir_contrato, volcar_json  # noqa: E402

    import main as aplicacion  # noqa: E402

    contrato = construir_contrato(aplicacion.app)

    DIR_CONTRATO.mkdir(parents=True, exist_ok=True)
    (DIR_CONTRATO / "rutas_snapshot.json").write_text(
        volcar_json(contrato["rutas"]), encoding="utf-8"
    )
    (DIR_CONTRATO / "openapi_snapshot.json").write_text(
        volcar_json(contrato["openapi"]), encoding="utf-8"
    )

    print(
        "Snapshot actualizado: "
        f"{len(contrato['rutas'])} pares (método, ruta), "
        f"{len(contrato['openapi']['paths'])} paths OpenAPI, "
        f"{len(contrato['openapi']['schemas'])} schemas."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
