"""Pruebas del Modo Profesor (Fase 7 Parte 9): grupos, inscripciones, progreso y ejercicios."""
import main


def _crear_usuario(motor, uid=2, email="alumno@example.com", nombre="Alumno Test"):
    with motor.begin() as conexion:
        conexion.exec_driver_sql(
            "INSERT OR IGNORE INTO usuario "
            "(id, email, nombre, password_hash, rol, activo, creado_en, totp_activo) VALUES "
            f"({uid}, '{email}', '{nombre}', '!hash!', 'alumno', 1, '2026-01-01 00:00:00', 0)"
        )


def _autenticar_como(Sesion, uid):
    with Sesion() as s:
        u = s.get(main.UsuarioDB, uid)
        _ = (u.id, u.email, u.nombre, u.rol, u.activo)
        return u


def test_profesor_crea_grupo_y_aparece_en_listado(client):
    r = client.post("/profesor/grupos", json={"nombre": "Contabilidad 1º ADE"})
    assert r.status_code == 201
    datos = r.json()
    assert datos["nombre"] == "Contabilidad 1º ADE"
    assert len(datos["codigoAcceso"]) >= 6
    grupo_id = datos["id"]

    # Aparece en el listado de grupos
    r_list = client.get("/profesor/grupos")
    assert r_list.status_code == 200
    grupos = r_list.json()
    g = next((x for x in grupos if x["id"] == grupo_id), None)
    assert g is not None
    assert g["codigoAcceso"] == datos["codigoAcceso"]


def test_alumno_se_une_con_codigo_y_ve_sus_grupos(client, motor, Sesion):
    _crear_usuario(motor, uid=2, email="alumno1@example.com", nombre="Alumno Uno")

    # 1. Profesor (Usuario 1) crea grupo
    r_grupo = client.post("/profesor/grupos", json={"nombre": "Grupo Finanzas"})
    assert r_grupo.status_code == 201
    codigo = r_grupo.json()["codigoAcceso"]

    # 2. Alumno (Usuario 2) se une con código erróneo -> 404
    u2 = _autenticar_como(Sesion, 2)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2

        assert client.post("/alumnos/unirse-grupo", json={"codigoAcceso": "INVALIDO"}).status_code == 404

        # Se une con código correcto -> 200
        r_unirse = client.post("/alumnos/unirse-grupo", json={"codigoAcceso": codigo})
        assert r_unirse.status_code == 200
        assert "Grupo Finanzas" in r_unirse.json()["nombre"]

        # Intentar unirse de nuevo -> 409
        assert client.post("/alumnos/unirse-grupo", json={"codigoAcceso": codigo}).status_code == 409

        # Aparece en mis grupos
        r_mis = client.get("/alumnos/mis-grupos")
        assert r_mis.status_code == 200
        assert len(r_mis.json()) == 1
        assert r_mis.json()[0]["codigoAcceso"] == codigo
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)


def test_profesor_consulta_progreso_de_alumno(client, motor, Sesion):
    _crear_usuario(motor, uid=2, email="alumno_ej@example.com", nombre="Alumno Practicas")

    # 1. Profesor (Usuario 1) crea primero un ejercicio para la prueba
    payload_ej = {
        "tema": "Compras",
        "nivel": 1,
        "titulo": "Compra simple",
        "enunciado": "Compra de mercaderias por 8000.",
        "pista": "600 y 400",
        "explicacion": "Explicacion pedagogica",
        "soluciones": [
            {
                "variante": "A",
                "debe": [{"cuenta": "600", "monto": 8000.0}],
                "haber": [{"cuenta": "400", "monto": 8000.0}],
            }
        ],
    }
    r_ej = client.post("/profesor/ejercicios", json=payload_ej)
    assert r_ej.status_code == 201
    ej_id = r_ej.json()["id"]

    # 2. Profesor crea grupo
    r_g = client.post("/profesor/grupos", json={"nombre": "Clase PGC"})
    assert r_g.status_code == 201
    g_id = r_g.json()["id"]
    cod = r_g.json()["codigoAcceso"]

    # 3. Alumno se une
    u2 = _autenticar_como(Sesion, 2)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2
        r_unir = client.post("/alumnos/unirse-grupo", json={"codigoAcceso": cod})
        assert r_unir.status_code == 200

        payload_intento = {
            "lineasDebe": [{"cuenta": "600", "monto": 8000.0}],
            "lineasHaber": [{"cuenta": "400", "monto": 8000.0}],
        }
        # Corregir ejercicio como alumno autenticado
        r_corr = client.post(f"/ejercicios/{ej_id}/corregir", json=payload_intento)
        assert r_corr.status_code == 200
        assert r_corr.json()["correcto"] is True

        # 4. Profesor consulta progreso de la clase
        main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        r_prog = client.get(f"/profesor/grupos/{g_id}/progreso")
        assert r_prog.status_code == 200
        alumnos = r_prog.json()
        assert len(alumnos) == 1
        assert alumnos[0]["email"] == "alumno_ej@example.com"
        assert len(alumnos[0]["intentos"]) == 1
        assert alumnos[0]["intentos"][0]["correcto"] is True
        assert alumnos[0]["porcentajeAcierto"] == 100.0
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)


def test_profesor_crea_ejercicio_personalizado(client):
    payload = {
        "tema": "Compras",
        "nivel": 2,
        "titulo": "Supuesto Examen - Compra a crédito",
        "enunciado": "Compramos mercaderías por 1.000 € más 21 % de IVA a crédito.",
        "pista": "Cuentas 600, 472 y 400",
        "explicacion": "El IVA soportado va al Debe junto a la compra.",
        "soluciones": [
            {
                "variante": "A",
                "debe": [
                    {"cuenta": "600", "monto": 1000.0},
                    {"cuenta": "472", "monto": 210.0},
                ],
                "haber": [
                    {"cuenta": "400", "monto": 1210.0},
                ],
            }
        ],
    }
    r = client.post("/profesor/ejercicios", json=payload)
    assert r.status_code == 201
    ej_creado = r.json()
    assert ej_creado["titulo"] == "Supuesto Examen - Compra a crédito"

    # Aparece en el listado general de ejercicios
    r_list = client.get(f"/ejercicios/{ej_creado['id']}")
    assert r_list.status_code == 200
    assert r_list.json()["enunciado"] == payload["enunciado"]


def test_alumno_resuelve_ejercicio_profesor_y_aparece_en_progreso(client, motor, Sesion):
    _crear_usuario(motor, uid=2, email="alumno_ade@example.com", nombre="Alumno ADE")

    # 1. Profesor (Usuario 1) crea ejercicio
    payload_ej = {
        "tema": "Compras",
        "nivel": 1,
        "titulo": "Compra mercaderias 8000",
        "enunciado": "Compra de mercaderias por 8.000 EUR.",
        "pista": "600 y 400",
        "explicacion": "Explicacion pedagogica",
        "soluciones": [
            {
                "variante": "A",
                "debe": [{"cuenta": "600", "monto": 8000.0}],
                "haber": [{"cuenta": "400", "monto": 8000.0}],
            }
        ],
    }
    r_ej = client.post("/profesor/ejercicios", json=payload_ej)
    assert r_ej.status_code == 201
    ej_id = r_ej.json()["id"]

    # 2. Profesor crea grupo
    r_g = client.post("/profesor/grupos", json={"nombre": "Grupo ADE Matutino"})
    assert r_g.status_code == 201
    g_id = r_g.json()["id"]
    cod = r_g.json()["codigoAcceso"]

    # 3. Alumno real (Usuario 2) se une al grupo y resuelve el ejercicio
    u2 = _autenticar_como(Sesion, 2)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2

        r_unir = client.post("/alumnos/unirse-grupo", json={"codigoAcceso": cod})
        assert r_unir.status_code == 200

        payload_intento = {
            "lineasDebe": [{"cuenta": "600", "monto": 8000.0}],
            "lineasHaber": [{"cuenta": "400", "monto": 8000.0}],
        }
        r_corr = client.post(f"/ejercicios/{ej_id}/corregir", json=payload_intento)
        assert r_corr.status_code == 200
        assert r_corr.json()["correcto"] is True

        # 4. Profesor (Usuario 1) consulta el progreso: debe reflejar 1 intento del alumno
        main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        r_prog = client.get(f"/profesor/grupos/{g_id}/progreso")
        assert r_prog.status_code == 200
        alumnos = r_prog.json()
        assert len(alumnos) == 1
        assert alumnos[0]["email"] == "alumno_ade@example.com"
        assert len(alumnos[0]["intentos"]) == 1
        assert alumnos[0]["intentos"][0]["ejercicioId"] == ej_id
        assert alumnos[0]["intentos"][0]["correcto"] is True
        assert alumnos[0]["porcentajeAcierto"] == 100.0
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)


def test_alumno_ajeno_o_de_otro_grupo_no_aparece_en_progreso(client, motor, Sesion):
    _crear_usuario(motor, uid=2, email="alumno_g1@example.com", nombre="Alumno Grupo 1")
    _crear_usuario(motor, uid=3, email="alumno_ajeno@example.com", nombre="Alumno Ajeno")

    # 1. Profesor crea grupo 1
    r_g1 = client.post("/profesor/grupos", json={"nombre": "Grupo 1"})
    g1_id = r_g1.json()["id"]
    cod1 = r_g1.json()["codigoAcceso"]

    # 2. Alumno 1 (Usuario 2) se une al grupo 1 y resuelve ejercicio
    u2 = _autenticar_como(Sesion, 2)
    u3 = _autenticar_como(Sesion, 3)
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)

    payload_ej = {
        "tema": "Ventas",
        "nivel": 1,
        "titulo": "Venta al contado",
        "enunciado": "Venta por 5000 EUR.",
        "pista": "572 y 700",
        "explicacion": "Explicacion pedagogica",
        "soluciones": [
            {
                "variante": "A",
                "debe": [{"cuenta": "572", "monto": 5000.0}],
                "haber": [{"cuenta": "700", "monto": 5000.0}],
            }
        ],
    }
    r_ej = client.post("/profesor/ejercicios", json=payload_ej)
    ej_id = r_ej.json()["id"]

    try:
        # Alumno 1 se une y resuelve
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u2
        r_unir = client.post("/alumnos/unirse-grupo", json={"codigoAcceso": cod1})
        assert r_unir.status_code == 200

        client.post(
            f"/ejercicios/{ej_id}/corregir",
            json={"lineasDebe": [{"cuenta": "572", "monto": 5000.0}], "lineasHaber": [{"cuenta": "700", "monto": 5000.0}]},
        )

        # 3. Alumno 2 (Usuario 3) es ajeno al Grupo 1 pero resuelve el mismo ejercicio
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: u3
        client.post(
            f"/ejercicios/{ej_id}/corregir",
            json={"lineasDebe": [{"cuenta": "572", "monto": 5000.0}], "lineasHaber": [{"cuenta": "700", "monto": 5000.0}]},
        )

        # 4. En el progreso del grupo 1 solo figura Alumno 1; Alumno 2 no se mezcla
        main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        r_prog = client.get(f"/profesor/grupos/{g1_id}/progreso")
        assert r_prog.status_code == 200
        alumnos = r_prog.json()
        assert len(alumnos) == 1
        assert alumnos[0]["email"] == "alumno_g1@example.com"
        assert not any(a["email"] == "alumno_ajeno@example.com" for a in alumnos)
    finally:
        if orig_override:
            main.app.dependency_overrides[main.get_usuario_actual] = orig_override
        else:
            main.app.dependency_overrides.pop(main.get_usuario_actual, None)