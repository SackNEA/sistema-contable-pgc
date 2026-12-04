"""
Tests para Fase 11 Parte 4: Tareas de profesor con fecha límite de entrega.
"""
from datetime import timedelta
import main
from main import UsuarioDB


def test_tarea_con_fecha_limite_vencida_bloquea_entrega(client, Sesion):
    """Si la fecha límite pasó, el alumno recibe 403 al intentar enviar corrección."""
    with Sesion() as s:
        prof = s.get(UsuarioDB, 120)
        if not prof:
            prof = UsuarioDB(
                id=120,
                email="prof_deadline@test.com",
                nombre="Profesor Plazos",
                password_hash=main.ph.hash("pass123"),
                rol="docente",
                activo=True,
                creado_en=main._ahora(),
            )
            s.add(prof)
            s.commit()
            s.refresh(prof)
            s.expunge(prof)

        alumno = s.get(UsuarioDB, 121)
        if not alumno:
            alumno = UsuarioDB(
                id=121,
                email="alumno_deadline@test.com",
                nombre="Alumno Tardón",
                password_hash=main.ph.hash("pass123"),
                rol="alumno",
                activo=True,
                creado_en=main._ahora(),
            )
            s.add(alumno)
            s.commit()
            s.refresh(alumno)
            s.expunge(alumno)

    def _auth_prof():
        with Sesion() as s:
            u = s.get(UsuarioDB, 120)
            s.expunge(u)
            return u

    def _auth_alum():
        with Sesion() as s:
            u = s.get(UsuarioDB, 121)
            s.expunge(u)
            return u

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_prof

    try:
        # 1. Profesor crea ejercicio y grupo
        r_ej = client.post("/profesor/ejercicios", json={
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Examen con Límite",
            "enunciado": "Compra al contado",
            "explicacion": "600 a 572",
            "es_borrador": False,
            "soluciones": [{"variante": "A", "debe": [{"cuenta": "600", "monto": 50.0}], "haber": [{"cuenta": "572", "monto": 50.0}]}],
        })
        assert r_ej.status_code == 201
        ej_id = r_ej.json()["id"]

        r_g = client.post("/profesor/grupos", json={"nombre": "Grupo Plazos"})
        assert r_g.status_code == 201
        g_id = r_g.json()["id"]
        cod = r_g.json()["codigoAcceso"]

        # 2. Alumno se inscribe
        main.app.dependency_overrides[main.get_usuario_actual] = _auth_alum
        r_unir = client.post("/alumnos/unirse-grupo", json={"codigoAcceso": cod})
        assert r_unir.status_code == 200

        # 3. Profesor asigna la tarea con fecha límite que YA VENCIÓ (ayer)
        main.app.dependency_overrides[main.get_usuario_actual] = _auth_prof
        fecha_ayer = (main._ahora() - timedelta(days=1)).strftime("%Y-%m-%d")
        r_asig = client.post(f"/profesor/grupos/{g_id}/ejercicios/{ej_id}?fecha_limite={fecha_ayer}")
        assert r_asig.status_code == 200

        # 4. Alumno consulta sus tareas y le sale 'fueraDePlazo': True
        main.app.dependency_overrides[main.get_usuario_actual] = _auth_alum
        r_lista = client.get(f"/alumnos/grupos/{g_id}/ejercicios")
        assert r_lista.status_code == 200
        tarea = r_lista.json()[0]
        assert tarea["fueraDePlazo"] is True
        assert tarea["fechaLimite"] is not None

        # 5. Alumno intenta entregar el ejercicio y el servidor lo bloquea con 403
        r_corr = client.post(f"/ejercicios/{ej_id}/corregir", json={
            "lineasDebe": [{"cuenta": "600", "monto": 50.0}],
            "lineasHaber": [{"cuenta": "572", "monto": 50.0}],
        })
        assert r_corr.status_code == 403
        assert "finalizó" in r_corr.json()["detail"]
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig