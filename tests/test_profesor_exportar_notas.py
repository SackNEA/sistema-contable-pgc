"""
Tests para Fase 11 Parte 5: Exportación de calificaciones de alumnos a CSV para profesores.
"""
import main
from main import UsuarioDB, IntentoEjercicioDB


def test_profesor_exporta_calificaciones_csv_correctamente(client, Sesion):
    """Verifica que el profesor pueda descargar el CSV con aciertos, notas sobre 10 y formato Excel."""
    with Sesion() as s:
        prof = s.get(UsuarioDB, 110)
        if not prof:
            prof = UsuarioDB(
                id=110,
                email="profesor_csv@test.com",
                nombre="Profesor Calificaciones",
                password_hash=main.ph.hash("pass123"),
                rol="docente",
                activo=True,
                creado_en=main._ahora(),
            )
            s.add(prof)
            s.commit()
            s.refresh(prof)
            s.expunge(prof)

        alumno = s.get(UsuarioDB, 111)
        if not alumno:
            alumno = UsuarioDB(
                id=111,
                email="alumno_csv@test.com",
                nombre="Alumno Calificado",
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
            u = s.get(UsuarioDB, 110)
            s.expunge(u)
            return u

    def _auth_alum():
        with Sesion() as s:
            u = s.get(UsuarioDB, 111)
            s.expunge(u)
            return u

    orig = main.app.dependency_overrides.get(main.get_usuario_actual)
    main.app.dependency_overrides[main.get_usuario_actual] = _auth_prof

    try:
        # 1. Profesor crea un ejercicio real en la base de datos
        r_ej = client.post("/profesor/ejercicios", json={
            "tema": "Compras",
            "nivel": 1,
            "titulo": "Compra simple",
            "enunciado": "Compra de mercaderías",
            "explicacion": "600 a 572",
            "es_borrador": False,
            "soluciones": [{
                "variante": "A",
                "debe": [{"cuenta": "600", "monto": 100.0}],
                "haber": [{"cuenta": "572", "monto": 100.0}],
            }],
        })
        assert r_ej.status_code == 201
        ej_id = r_ej.json()["id"]

        # 2. Profesor crea grupo
        r_g = client.post("/profesor/grupos", json={"nombre": "Clase de Contabilidad II"})
        assert r_g.status_code == 201
        g_id = r_g.json()["id"]
        cod = r_g.json()["codigoAcceso"]

        # 3. Alumno se inscribe
        main.app.dependency_overrides[main.get_usuario_actual] = _auth_alum
        r_unir = client.post("/alumnos/unirse-grupo", json={"codigoAcceso": cod})
        assert r_unir.status_code == 200

        # 4. Registrar un intento acertado del alumno con el ejercicio creado
        with Sesion() as s:
            intento = IntentoEjercicioDB(
                alumno_id=111,
                ejercicio_id=ej_id,
                correcto=True,
                errores_count=0,
                creado_en=main._ahora(),
            )
            s.add(intento)
            s.commit()

        # 5. Profesor descarga las calificaciones en CSV
        main.app.dependency_overrides[main.get_usuario_actual] = _auth_prof
        r_csv = client.get(f"/profesor/grupos/{g_id}/exportar-notas")
        assert r_csv.status_code == 200
        assert "text/csv" in r_csv.headers["content-type"]
        assert "attachment" in r_csv.headers["content-disposition"]

        texto_csv = r_csv.content.decode("utf-8")
        assert "Nombre del Alumno;Email;Fecha Inscripción" in texto_csv
        assert "Alumno Calificado" in texto_csv
        assert "alumno_csv@test.com" in texto_csv
        assert "100.0%" in texto_csv
        assert "10.0" in texto_csv
        assert "Sobresaliente" in texto_csv
    finally:
        main.app.dependency_overrides[main.get_usuario_actual] = orig