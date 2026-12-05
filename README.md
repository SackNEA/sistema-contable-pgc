# Sistema Contable PGC — Plataforma Educativa de Contabilidad

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.142.2-009688?logo=fastapi&logoColor=white)
![Pruebas](https://img.shields.io/badge/pruebas-249%20superadas-22c55e)
![Licencia](https://img.shields.io/badge/licencia-MIT-yellow)
![CI](https://github.com/SackNEA/sistema-contable-pgc/actions/workflows/ci.yml/badge.svg)

Aplicación web **educativa** para la práctica del Plan General Contable
español (PGC). Permite llevar un diario y un mayor sincronizados, resolver
ejercicios con corrección automática y trabajar en grupo bajo la supervisión
del profesor.

> ⚠️ **Aviso importante:** esta es una **herramienta educativa de práctica
> del PGC**. **No sustituye a un software contable homologado** ni sirve para
> la llevanza real de la contabilidad de una empresa.

---

## Índice

- [Enfoque educativo](#enfoque-educativo)
- [Funcionalidades](#funcionalidades)
- [Capturas de pantalla](#capturas-de-pantalla)
- [Arquitectura del proyecto](#arquitectura-del-proyecto)
- [Instalación](#instalación)
- [Verificación y calidad](#verificación-y-calidad)
- [Contribuir](#contribuir)
- [Seguridad](#seguridad)
- [Licencia](#licencia)

---

## Enfoque educativo

El proyecto nace para una aula, no para un despacho. Todo está pensado para
que un alumno pueda:

1. **Practice sin miedo**: los datos de demostración son inventados y el
   entorno se monta en un solo comando.
2. **Entienda el porqué**: cada ejercicio incluye una pista y una explicación
   pedagógica que se muestra al acertar.
3. **Trabaje en grupo**: el profesor crea grupos, asigna ejercicios y consulta
   el progreso y las notas de su grupo.
4. **Practique sin instalar nada**: la aplicación es una PWA instalable en el
   móvil o en el portátil, sin tienda de aplicaciones.

El PGC es la referencia: las cuentas, los libros de IVA, los modelos
trimestrales 111 y 115 y la cadena de VeriFactu siguen la terminología y la
lógica del plan español.

---

## Funcionalidades

### Contabilidad

- **Diario y Mayor sincronizados por hojas**: cada *hoja* es un libro de
  asientos; el mayor se recalcula a partir del diario, y ambos comparten los
  mismos datos y filtros.
- **Dos modos de apunte**: vista de **tabla** (rápida, con teclado) y
  **Apunte Clásico** (debe/haber a dos columnas, la más cercana al papel).
- **Cálculo de intereses** y **amortización de préstamos** (sistema francés),
  con el desglose de la cuota, los intereses de cada plazo y el total
  devengado.
- **Plan de Contabilidad (PGC)** consultable con glosario de cuentas.
- **Informes contables**: balance de comprobación de sumas y saldos y cuenta
  de pérdidas y ganancias de la hoja activa, con exportación a CSV.
- **Herramientas de cálculo**: calculadora contable, umbral de rentabilidad
  (punto muerto), subcuentas personalizadas y asientos recurrentes.
- **Terceros**: alta de clientes y proveedores con subcuenta, CIF/NIF,
  sector y control de baja.
- **Cobros y pagos pendientes**: control de vencimientos de terceros.

### Facturación e impuestos

- **Facturas emitidas y recibidas** con borradores, IVA configurable
  (0 %, 4 %, 10 %, 21 %) y cuenta de contrapartida validada por tipo.
- **Libros de IVA**: libro de registro y resumen trimestral de IVA
  soportado y repercutido.
- **Modelos fiscales trimestrales 111 y 115** (AEAT) con cálculo a partir del
  libro de IVA.
- **VeriFactu**: cadena de hash por factura y verificación de la cadena
  completa de una hoja.
- **Impuesto sobre sociedades**: estimación a partir del resultado contable.

### Activo fijo, nóminas y cierre

- **Inmovilizado**: alta de activos, **cuadro de amortización** y generación
  del asiento anual de amortización.
- **Nóminas**: generación del asiento de devengo de salarios y cotizaciones
  sociales.
- **Conciliación bancaria**: análisis automático del extracto frente a los
  asientos registrados.
- **Ajustes de cierre**: regularización de existencias, periodificación de
  ingresos y gastos, y deterioro de inmovilizado.
- **Cuentas anuales abreviadas** (endpoint de la API): balance de sumas y
  saldos y cuenta de pérdidas y ganancias en JSON, listos para exportar.
- **Presupuestos**: partidas presupuestarias y comparativa entre lo
  presupuestado y lo real.

### Módulo de aprendizaje

- **Ejercicios del PGC** cargados desde `data/ejercicios.json`, con niveles
  (1 = básico, 2 = intermedio, 3 = avanzado), temas y **variantes de
  solución** admitidas.
- **Guías / Resúmenes prácticos** (`data/guias_asientos.json`): una sección de
  lectura con 10 guías que explican **cómo se hace cada asiento** del PGC
  (qué cuentas van en el Debe y en el Haber, un ejemplo numérico paso a paso y
  los errores típicos de examen), con buscador y acceso directo a los
  ejercicios del mismo tema.
- **Corrección automática** del Debe y el Haber del alumno, con la
  **pista** y la **explicación** al acertar.
- **Grupos de clase**: el alumno se une con un código, el profesor asigna
  ejercicios y sigue el **progreso** del grupo.
- **Vista de profesor**: estadísticas de aciertos y **exportación de notas**.

### Asistente de IA

- **Propuesta de asiento con IA** a partir de una frase en lenguaje natural
  (por ejemplo: *"cobro 1.500 euros de un cliente"*), usando **Groq**
  (`GROQ_API_KEY`). Si no hay clave configurada, el servicio responde con un
  aviso claro en lugar de fallar.

### Plataforma y seguridad

- **Modo Demo en 1 clic (sin registro)**: cualquier visitante abre una sesión de
  prueba con un botón, sin crear cuenta ni contraseña. La cuenta demo está
  **aislada** (empresa, terceros y diario propios, con asientos PGC cuadrados
  precargados), marcada como demo, **se borra automáticamente a las 24 h**, no
  puede usar funciones de profesor ni de administración y tiene una **cuota de
  IA reducida**. Se puede desactivar con `DEMO_MODE_ENABLED=false`.
- **PWA instalable** (`manifest.json` + `sw.js`), modo claro/oscuro y diseño
  adaptable a móvil y escritorio.
- **Multiempresa**: varias empresas por usuario, con roles (administrador,
  editor, lector), auditoría de actividad y copia de seguridad.
- **Cuentas de usuario** con verificación en dos pasos (TOTP), recuperación
  de contraseña, exportación de datos y baja de cuenta (RGPD).
- **Cabeceras de seguridad** (CSP, HSTS), límite de tamaño de las peticiones,
  limitación de intentos de acceso y aislamiento de datos por empresa.

---

## Capturas de pantalla

### Módulo Aprende

![Vista de aprendizaje con los ejercicios del PGC](docs/screenshots/aprender.png)

*Banco de ejercicios del PGC con niveles, temas y corrección automática.*

### Diario contable

![Diario contable con el mayor sincronizado](docs/screenshots/diario.png)

*Diario y Mayor sincronizados: un asiento registrado aparece al instante en
el mayor.*

> Las imágenes se añaden en `docs/screenshots/`. Si vas a aportar una captura,
> usa un formato PNG ligero y **no incluyas datos reales de personas o
> empresas**.

---

## Arquitectura del proyecto

```
.
├── main.py                  # Fachada de compatibilidad: entrypoint "main:app"
├── app/                     # Aplicación real (FastAPI)
│   ├── api/
│   │   ├── deps.py          # Autenticación, multi-tenancy y cabeceras de empresa
│   │   └── routers/         # Endpoints por dominio (auth, diario, aprender,…)
│   ├── core/                # Configuración, seguridad, middleware y reloj
│   ├── models/              # Modelos ORM (SQLAlchemy 2.x)
│   ├── schemas/             # Esquemas de entrada/salida (Pydantic 2)
│   ├── services/            # Lógica de dominio (hojas, ejercicios, IVA,…)
│   ├── db.py                # Motor, sesión y base declarativa
│   └── main.py              # Construcción de la aplicación y ciclo de vida
├── frontend/                # PWA en un único HTML + manifest.json + sw.js
├── data/
│   ├── ejercicios.json      # Banco de ejercicios del PGC (editable sin Python)
│   └── guias_asientos.json  # Guías prácticas: cómo hacer cada asiento (PGC)
├── scripts/
│   ├── verificar.ps1        # Gate de verificación (pruebas + compilación)
│   ├── seed_demo.py         # Datos de demostración 100 % ficticios
│   ├── crear_admin.py       # Alta de usuario administrador
│   ├── actualizar_snapshot.py # Regenera el snapshot del contrato de API
│   └── extraer.py           # Mapa del proyecto para trabajar con fragmentos
├── tests/                   # Pruebas con pytest + snapshot del OpenAPI
├── docs/screenshots/        # Capturas de pantalla
├── requirements.txt         # Dependencias de ejecución (versiones fijadas)
├── requirements-dev.txt     # Dependencias de desarrollo y CI
└── pyproject.toml           # Configuración de ruff y bandit
```

**Ideas clave**

- La API es el contrato con la PWA: las rutas y el JSON no se cambian sin
  motivo. El snapshot `tests/` avisa si cambia la forma de una respuesta.
- El aislamiento por empresa se resuelve en `app/api/deps.py`: cada petición
  escribe y lee en la empresa activa de la cabecera `X-Empresa-Id`.
- El frontend es un único HTML con JavaScript propio: sin proceso de
  compilación y sin dependencias que instalar.

---

## Instalación

### Requisitos

- **Python 3.13** (probado en 3.13; la configuración de `ruff` fija `py313`).
- Ninguna base de datos externa: en local se usa **SQLite**. Para producción
  se admite **PostgreSQL** con `psycopg2`.
- Opcional: una **clave de Groq** (`GROQ_API_KEY`) para el asistente de IA.

### Windows (PowerShell)

```powershell
# 1. Entorno virtual
py -3 -m venv .venv
.venv\Scripts\activate

# 2. Dependencias
py -3 -m pip install --upgrade pip
py -3 -m pip install -r requirements.txt

# 3. Configuración: copia el ejemplo y ajústalo
copy .env.example .env

# 4. Datos de demostración (empresa, terceros y asientos ficticios)
py -3 scripts/seed_demo.py --db sqlite:///./classic_apunte.db --password "MiClaveDemo1!"

# 5. Usuario administrador (la contraseña se pide por teclado)
py -3 scripts/crear_admin.py --email admin@tu-escuela.es

# 6. Arrancar la aplicación
py -3 -m uvicorn main:app --reload
```

### Linux y macOS (bash/zsh)

```bash
# 1. Entorno virtual
python3 -m venv .venv
source .venv/bin/activate

# 2. Dependencias
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 3. Configuración: copia el ejemplo y ajústalo
cp .env.example .env

# 4. Datos de demostración (empresa, terceros y asientos ficticios)
python scripts/seed_demo.py --db sqlite:///./classic_apunte.db --password "MiClaveDemo1!"

# 5. Usuario administrador (la contraseña se pide por teclado)
python scripts/crear_admin.py --email admin@tu-escuela.es

# 6. Arrancar la aplicación
python -m uvicorn main:app --reload
```

La aplicación queda disponible en <http://127.0.0.1:8000>. En modo
`development` la documentación interactiva de la API está en
<http://127.0.0.1:8000/docs>.

### Probar la aplicación sin registro (Modo Demo)

Al abrir la aplicación, el botón **«Probar Modo Demo (sin registro)»** (en el
diálogo de acceso y en la barra superior) abre una sesión de prueba al
instante:

- No hace falta crear cuenta ni escribir contraseña.
- La sesión trae una **empresa de ejemplo con terceros y 3 asientos PGC
  cuadrados** ya cargados, para poder trabajar en el Diario y en Aprende desde
  el primer momento.
- Cada visitante tiene su **propia cuenta aislada** (`@demo.correo-ficticio.es`);
  dos sesiones demo nunca ven los datos de la otra.
- Las cuentas demo **no pueden** crear empresas, gestionar miembros ni usar el
  módulo de profesor, y su cuota del asistente de IA es menor.
- Todo lo creado en una sesión demo **se borra automáticamente 24 h después**.

Para desactivarlo (por ejemplo, en una instalación privada), pon
`DEMO_MODE_ENABLED=false` en el `.env` y reinicia la aplicación.

### Variables de entorno

Las essentials están en `.env.example`:

| Variable | Para qué sirve |
| -------- | -------------- |
| `ENVIRONMENT` | `development` o `production`. En producción se exige `SECRET_KEY` de 32 caracteres o más. |
| `SECRET_KEY` | Clave de firma de los tokens JWT. **Nunca** la publiques ni la subas al repositorio. |
| `TOKEN_MINUTOS` | Duración de la sesión en minutos (60 por defecto). |
| `PASSWORD_RESET_MODE` | `dev` (devuelve el token para probar) o `email`. En producción se fuerza `email`. |
| `DEMO_MODE_ENABLED` | `true` (por defecto) habilita el acceso en 1 clic al Modo Demo. Con `false` la ruta `POST /auth/demo` responde 403 y el botón avisa de que el modo no está disponible. |
| `DEMO_IA_LIMITE_DIA` | Propuestas del asistente de IA permitidas por día y cuenta demo (`3` por defecto; `0` desactiva la IA en el Modo Demo). |
| `DATABASE_URL` | `sqlite:///./classic_apunte.db` en local o `postgresql+psycopg2://…` en producción. |
| `ALLOWED_ORIGINS` | Orígenes permitidos, separados por comas. En producción **no** puede ser `*`. |
| `GROQ_API_KEY` | Clave de Groq para el asistente de IA. Sin ella, el módulo responde que no está disponible. |

### Desinstalar el entorno

```powershell
Remove-Item -Recurse .venv
Remove-Item classic_apunte.db
```

---

## Verificación y calidad

El proyecto trae un **gate** obligatorio que ejecuta la batteries completa de
pruebas y compila todos los módulos:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verificar.ps1
```

Salida esperada:

```
== pytest ==
249 passed
== compileall ==
GATE OK
```

Equivalente en Linux y macOS:

```bash
python -m pytest -o addopts="" -q
python -m compileall -q main.py conftest.py app scripts tests
```

Además, la integración continua de GitHub Actions (`.github/workflows/ci.yml`)
ejecuta en cada *push* y cada *pull request*:

| Comprobación | Qué revisa |
| ------------ | ---------- |
| `ruff check .` | Estilo y errores de código (imports sin usar, comparaciones fragile, variables muertas…). |
| `bandit -c pyproject.toml -r .` | Patrones de seguridad: secretos en el código, inyección, uso inseguro de `subprocess`… |
| `pip-audit --requirement requirements-dev.txt` | Vulnerabilidades conocidas en las dependencias fijadas. |
| `python -m compileall` | Que todos los módulos compilan. |
| `pytest` | Las 249 pruebas, incluida la del contrato de la API. |

Para trabajar con las herramientas de calidad en local:

```powershell
py -3 -m pip install -r requirements-dev.txt
py -3 -m ruff check .
py -3 -m bandit -c pyproject.toml -r .
```

---

## Contribuir

Las dos formas de colaborar están explicadas en
**[CONTRIBUTING.md](CONTRIBUTING.md)**:

- **Docentes y estudiantes**: añadir ejercicios nuevos **sin escribir
  Python**. Los ejercicios viven en `data/ejercicios.json` y la guía explica,
  paso a paso, la estructura exacta del JSON, las reglas de cuadre del Debe y
  el Haber, los límites de cada campo y los errores más habituales.
- **Desarrolladores**: tocar el código de la aplicación siguiendo las
  convenciones del repositorio, pasando el gate antes de abrir un *pull
  request*.

Resumen rápido para añadir un ejercicio:

```json
{
  "id": 14,
  "tema": "Compras",
  "nivel": 1,
  "titulo": "Compra de mercaderías al contado",
  "enunciado": "El 10/03 la empresa compra mercaderías por 1.200 € y paga con caja.",
  "pista": "¿Qué cuenta recoge las mercaderías compradas?",
  "explicacion": "La compra se carga en la 600 por su importe y se paga con caja (570).",
  "validado_por": "Departamento de Contabilidad",
  "soluciones": [
    {
      "variante": "A",
      "debe": [ { "cuenta": "600", "monto": 1200.0 } ],
      "haber": [ { "cuenta": "570", "monto": 1200.0 } ]
    }
  ]
}
```

Recuerda: **todos los datos deben ser ficticios**.

---

## Seguridad

Los fallos de seguridad se reportan por el canal privado del repositorio
(**Security → Advisories → Report a vulnerability**), **nunca** en un *issue*
público. El procedimiento completo, los plazos de respuesta y las
recomendaciones de despliegue están en **[SECURITY.md](SECURITY.md)**.

Este repositorio **no contiene datos reales** de personas, empresas ni
operaciones contables: los datos de demostración se generan con
`scripts/seed_demo.py` y son 100 % inventados.

---

## Licencia

Distribuido bajo la licencia **MIT**. Consulta el fichero
[LICENSE](LICENSE) para el texto completo.

Copyright (c) 2026 SackNEA.
