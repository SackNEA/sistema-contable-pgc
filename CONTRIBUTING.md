# Cómo contribuir a Classic Apunte

Classic Apunte es una PWA de contabilidad (PGC español) usada como material
didáctico. Hay dos formas muy distintas de colaborar:

- **Docentes y estudiantes**: añadir ejercicios nuevos **sin escribir Python**
  (ver la [guía de ejercicios](#añadir-ejercicios-sin-programar)).
- **Desarrolladores**: tocar el código de la aplicación.

---

## 1. Añadir ejercicios sin programar

Todo el contenido educativo vive en un único archivo:
**[`data/ejercicios.json`](data/ejercicios.json)**. No hace falta tocar Python,
instalar nada ni usar la terminal: basta con abrir ese archivo con cualquier
editor de texto (Bloc de notas, Notepad++, VS Code…) y guardarlo.

### Paso 1 · Copia un ejercicio existente

Abre `data/ejercicios.json` y busca un ejercicio parecido al que quieres crear
(el archivo es una lista de objetos, cada uno con un ejercicio). **Copia el
objeto completo**, incluidas las llaves `{}`, y pégalo **al final de la lista**,
justo antes del corchete de cierre `]`.

```json
[
  { ... },          <-- otros ejercicios
  { ...tu ejercicio... }   <-- pega aquí, con coma delante
]
```

> **Importante:** entre un objeto y el siguiente debe haber una **coma** `,`.
> Si la olvidas, el archivo no será JSON válido y la aplicación no arrancará.

### Paso 2 · Completa los campos

Cada ejercicio es un objeto con estas claves (las **obligatorias** están
marcadas):

| Campo           | Obligatorio | Qué es                                                       | Límites                        |
| --------------- | :---------: | ----------------------------------------------------------- | ------------------------------ |
| `id`            |      ✅      | Número único del ejercicio                                  | Entero ≥ 1, sin repetir        |
| `tema`          |      ✅      | Temática del PGC (`Compras`, `Ventas`, `Nóminas`…)           | 1–50 caracteres                |
| `nivel`         |      ✅      | Dificultad: 1 = básico, 2 = intermedio, 3 = avanzado        | Entero ≥ 1                     |
| `titulo`        |      ✅      | Título del supuesto                                          | 1–150 caracteres               |
| `enunciado`     |      ✅      | Texto del problema con todos los datos                      | 1–1000 caracteres              |
| `pista`         |      ❌      | Ayuda sin desvelar la solución                              | 0–500 caracteres (por defecto `""`) |
| `explicacion`   |      ✅      | Por qué la solución es correcta (se ve al acertar)         | 1–2000 caracteres              |
| `validado_por`  |      ❌      | Nombre del docente que lo ha revisado                       | 0–100 caracteres (por defecto `""`) |
| `soluciones`    |      ✅      | Lista de **variantes correctas**                            | Al menos una                   |

### Paso 3 · Escribe las soluciones (el Debe y el Haber)

`soluciones` es una lista de variantes. Cada variante tiene:

| Campo      | Obligatorio | Qué es                                                     | Límites                    |
| ---------- | :---------: | --------------------------------------------------------- | -------------------------- |
| `variante` |      ✅      | Letra o código de la variante (`A`, `B`…)                 | 1–10 caracteres, sin repetir |
| `debe`     |      ✅      | Lista de partidas del **Debe**                             | Al menos una partida      |
| `haber`    |      ✅      | Lista de partidas del **Haber**                            | Al menos una partida      |

Cada partida (`debe` y `haber`) tiene dos campos:

| Campo    | Qué es                                          | Límites                     |
| -------- | ----------------------------------------------- | --------------------------- |
| `cuenta` | Código de la cuenta del PGC (`600`, `472`, `400`) | 1–12 caracteres, no vacío  |
| `monto`  | Importe en euros                                | ≥ 0, máximo 2 decimales     |

**Reglas que la aplicación comprueba (y que debes respetar):**

1. **El asiento tiene que cuadrar**: la suma del `debe` debe ser **exactamente
   igual** a la suma del `haber`. Si no, la aplicación rechazará el ejercicio.
2. **Ninguna partida puede tener `monto: 0`** y **ninguna puede tener la cuenta
   vacía**.
3. Cada ejercicio necesita al menos una variante, y dos variantes del mismo
   ejercicio no pueden llamarse igual.
4. El `id` debe ser único en todo el archivo. Usa el siguiente número libre
   (mira el `id` más alto que exista y súmale uno).

### Ejemplo completo y comentado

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
      "debe": [
        { "cuenta": "600", "monto": 1200.0 }
      ],
      "haber": [
        { "cuenta": "570", "monto": 1200.0 }
      ]
    }
  ]
}
```

### Ejercicio con dos variantes aceptadas

Cuando un mismo enunciado admite dos respuestas igualmente válidas, añade dos
variantes: la aplicación daría por buena la primera con la que el alumno
acierte.

```json
"soluciones": [
  {
    "variante": "A",
    "debe": [ { "cuenta": "600", "monto": 1200.0 } ],
    "haber": [ { "cuenta": "400", "monto": 1200.0 } ]
  },
  {
    "variante": "B",
    "debe": [ { "cuenta": "600", "monto": 1200.0 } ],
    "haber": [ { "cuenta": "570", "monto": 1200.0 } ]
  }
]
```

### Paso 4 · Comprueba que funciona

1. **Reinicia la aplicación** (los ejercicios se cargan al arrancar).
2. Entra en la sección de ejercicios y busca el nuevo por su `titulo`.
3. Resuélvelo como lo haría un alumno: si el Debe y el Haber cuadran y las
   cuentas son las esperadas, la aplicación lo marca como correcto y muestra la
   `explicacion`.

Si la aplicación **no arranca** o el ejercicio no aparece, el archivo tiene un
error de formato. Los mensajes del log son explícitos, por ejemplo:

```
Error en ejercicio id=14: campo 'soluciones -> 0 -> debe -> 1 -> monto':
monto debe ser mayor o igual a 0
```

o

```
Error en ejercicio id=14: campo 'soluciones -> 0': Value error,
variante 'A' descuadrada: Debe (1200.00) != Haber (1000.00)
```

o

```
Hay ejercicios con id repetido en el archivo: 14
```

### Errores frecuentes

| Síntoma                                   | Causa                                                    |
| ----------------------------------------- | -------------------------------------------------------- |
| `SyntaxError` / la app no arranca         | Coma que falta o sobrante, o comillas sin cerrar         |
| `Hay ejercicios con id repetido`          | Has reutilizado un `id`                                  |
| `variante 'A' descuadrada`                | La suma del Debe no coincide con la del Haber             |
| `la línea N del Debe tiene cuenta vacía`  | Falta `cuenta` o se ha escrito `"cuenta": ""`            |
| `la línea N del Debe tiene monto 0`       | Has puesto `"monto": 0`                                   |
| El ejercicio no aparece                   | No has reiniciado la aplicación                           |
| No se ven las soluciones al acertar       | `explicacion` vacía: es obligatoria                      |

> **Nunca incluyas datos reales** de clientes, proveedores, nóminas o personas.
> Todos los ejercicios deben ser **ficticios**.

---

## 2. Contribuir al código

### Preparación

```bash
py -3 -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements-dev.txt
```

### Reglas básicas

- Rama con nombre descriptivo a partir de `main`.
- Un cambio = un commit, con mensajes en estilo Conventional Commits
  (`feat:`, `fix:`, `docs:`, `security:`, `refactor:`, `test:`, `chore:`).
- No incluyas secretos, `.db` ni claves de API. Usa `.env` (ver `.env.example`).
- Los datos de ejemplo siempre ficticios.

### Antes de abrir un Pull Request

Ejecuta el gate completo (unos ~60 s):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verificar.ps1
```

El gate ejecuta los tests y la compilación de todos los módulos. El CI de
GitHub Actions ejecuta además `ruff check`, `bandit` y `pip-audit`; los tres
tienen que salir en verde.

Si añades dependencias, actualiza `requirements.txt` (runtime) o
`requirements-dev.txt` (desarrollo) manteniendo las versiones fijadas.

### Estructura del proyecto

| Ruta                | Contenido                                                |
| ------------------- | -------------------------------------------------------- |
| `main.py`           | Fachada de compatibilidad (entrypoint `main:app`)         |
| `app/`              | Aplicación real: `core/`, `db.py`, `models/`, `schemas/`, `services/`, `api/` |
| `frontend/`         | PWA (HTML + JS en un único archivo)                      |
| `data/`             | Ejercicios pedagógicos en JSON                             |
| `scripts/`          | Utilidades (gate, snapshot, seed, alta de administrador)   |
| `tests/`            | Tests, incluido el snapshot del contrato de API          |

### Contrato de API

La API es el contrato con la PWA y con las apps de los alumnos: las rutas, los
métodos, los códigos de estado y el JSON **no se cambian sin motivo**. Si
añades un campo a una respuesta, actualiza el snapshot:

```bash
py -3 scripts/actualizar_snapshot.py
```

---

## 3. Preguntas frecuentes

**¿Puedo usar mis propios datos de clase?**
Sí, pero **sólo datos ficticios**. Si quieres cargar casos reales, usa una base
de datos local y no subas nunca su contenido al repositorio.

**¿Necesito instalar Python para añadir ejercicios?**
No. Sólo necesitas un editor de texto.

**¿Cómo cambio los datos de demostración?**
`py -3 scripts/seed_demo.py --db sqlite:///./mi_base.db --password "MiClave1!"`
crea una empresa demo (con sus clientes, proveedores y asientos cuadrados) y un
usuario de ejemplo. Todos los datos son ficticios y la contraseña nunca se
guarda en el repositorio: si omites `--password`, el script te la pide por
teclado o genera una aleatoria.
