"""
Tests para Fase 7 Parte 11: Visibilidad de ejercicios, borradores y asignación a grupos.
"""

import main
from main import (
    UsuarioDB,
)


def _crear_usuario_test(Sesion, uid: int, email: str, rol: str = "alumno", nombre: str = "Test"):
    with Sesion() as s:
        u = s.get(UsuarioDB, uid)
        if not u:
            u = UsuarioDB(
                id=uid,
                email=email,
                nombre=nombre,
                password_hash=main.ph.hash("password123"),
                rol=rol,
                activo=True,
                creado_en=main._ahora(),
            )
            s.add(u)
            s.commit()
            s.refresh(u)
        return u


def test_ejercicio_borrador_profesor_no_visible_para_alumnos(client, Sesion):
    """Un borrador de profesor solo lo ve su autor; para alumnos y anónimos es 404."""
    prof = _crear_usuario_test(Sesion, 10, "prof_vis@test.com", rol="docente", nombre="Profesor Vis")
    alumno = _crear_usuario_test(Sesion, 11, "alumno_vis@test.com", rol="alumno", nombre="Alumno Vis")

    # 1. Profesor crea un ejercicio en borrador
    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = lambda: prof

    try:
        payload_borrador = {
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Ejercicio Borrador Oculto",
            "enunciado": "Enunciado borrador",
            "pista": "600",
            "explicacion": "Explicación borrador",
            "es_borrador": True,
            "soluciones": [
                {
                    "variante": "A",
                    "debe": [{"cuenta": "600", "monto": 100.0}],
                    "haber": [{"cuenta": "572", "monto": 100.0}],
                }
            ],
        }
        r_crear = client.post("/profesor/ejercicios", json=payload_borrador)
        assert r_crear.status_code == 201
        ej_id = r_crear.json()["id"]

        # El profesor sí puede verlo
        r_ver_prof = client.get(f"/ejercicios/{ej_id}")
        assert r_ver_prof.status_code == 200

        # 2. Alumno intenta verlo y recibe 404
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: alumno
        r_ver_alumno = client.get(f"/ejercicios/{ej_id}")
        assert r_ver_alumno.status_code == 404

        # 3. Usuario anónimo recibe 404
        main.app.dependency_overrides.pop(main.get_usuario_actual, None)
        r_ver_anon = client.get(f"/ejercicios/{ej_id}")
        assert r_ver_anon.status_code == 404
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig_override


def test_asignar_desasignar_y_salir_grupo(client, Sesion):
    """Flujo completo de asignación de ejercicio a clase y salida del alumno."""
    prof = _crear_usuario_test(Sesion, 20, "prof_asig@test.com", rol="docente")
    alumno = _crear_usuario_test(Sesion, 21, "alumno_asig@test.com", rol="alumno")

    orig_override = main.app.dependency_overrides.get(main.get_usuario_actual)
    try:
        # 1. Profesor crea ejercicio y grupo
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: prof
        r_ej = client.post("/profesor/ejercicios", json={
            "tema": "Ventas",
            "nivel": 1,
            "titulo": "Venta Asignada",
            "enunciado": "Venta por 500",
            "explicacion": "700 a 572",
            "es_borrador": False,
            "soluciones": [{
                "variante": "A",
                "debe": [{"cuenta": "572", "monto": 500.0}],
                "haber": [{"cuenta": "700", "monto": 500.0}],
            }],
        })
        assert r_ej.status_code == 201
        ej_id = r_ej.json()["id"]

        r_grupo = client.post("/profesor/grupos", json={"nombre": "Clase Asignaciones"})
        assert r_grupo.status_code == 201
        g_id = r_grupo.json()["id"]
        cod = r_grupo.json()["codigoAcceso"]

        # 2. Profesor asigna el ejercicio al grupo
        r_asig = client.post(f"/profesor/grupos/{g_id}/ejercicios/{ej_id}")
        assert r_asig.status_code == 200
        assert r_asig.json()["asignado"] is True

        # 3. Alumno se une al grupo
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: alumno
        r_unir = client.post("/alumnos/unirse-grupo", json={"codigoAcceso": cod})
        assert r_unir.status_code == 200

        # 4. Alumno consulta los ejercicios asignados a la clase
        r_mis_ej = client.get(f"/alumnos/grupos/{g_id}/ejercicios")
        assert r_mis_ej.status_code == 200
        lista = r_mis_ej.json()
        assert len(lista) == 1
        assert lista[0]["id"] == ej_id
        assert lista[0]["superado"] is False

        # 5. Alumno resuelve el ejercicio
        r_corr = client.post(f"/ejercicios/{ej_id}/corregir", json={
            "lineasDebe": [{"cuenta": "572", "monto": 500.0}],
            "lineasHaber": [{"cuenta": "700", "monto": 500.0}],
        })
        assert r_corr.status_code == 200
        assert r_corr.json()["correcto"] is True

        # Ahora el ejercicio figura como superado
        r_mis_ej2 = client.get(f"/alumnos/grupos/{g_id}/ejercicios")
        assert r_mis_ej2.json()[0]["superado"] is True

        # 6. Alumno abandona el grupo voluntariamente
        r_salir = client.post(f"/alumnos/grupos/{g_id}/salir")
        assert r_salir.status_code == 200
        assert r_salir.json()["salido"] is True

        # Ya no tiene acceso a los ejercicios de ese grupo
        r_mis_ej3 = client.get(f"/alumnos/grupos/{g_id}/ejercicios")
        assert r_mis_ej3.status_code == 403

        # 7. Profesor desasigna el ejercicio del grupo
        main.app.dependency_overrides[main.get_usuario_actual] = lambda: prof
        r_desasig = client.delete(f"/profesor/grupos/{g_id}/ejercicios/{ej_id}")
        assert r_desasig.status_code == 200
        assert r_desasig.json()["desasignado"] is True
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig_override