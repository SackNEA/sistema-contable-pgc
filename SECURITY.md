# Política de seguridad

## Versiones con soporte

| Versión | Soporte          |
| ------- | ---------------- |
| `main`  | ✅ Soportada     |
| `< 1.0` | ⚠️ Solo seguridad |

Classic Apunte se distribuye bajo la licencia MIT. Mientras el proyecto no
llegue a la versión 1.0, se reciben correcciones de seguridad sobre `main`.

## Cómo reportar una vulnerabilidad

**No abras un issue público para reportar un fallo de seguridad.**

Utiliza el canal privado de GitHub:

1. Ve a **Security** → **Advisories** → **Report a vulnerability** en la
   pestaña *Security* del repositorio.
2. Describe el problema con los pasos para reproducirlo.

Si no puedes usar los avisos de seguridad, escribe un email privado al
mantenimiento del repositorio (publicado en la pestaña *About* del proyecto)
sin mencionar el fallo en ningún issue, PR ni discusión pública.

### Qué conviene incluir

- Tipo de vulnerabilidad (autenticación, multi-tenancy, inyección, XSS…).
- Pasos para reproducirla y versión/commit afectado.
- Impacto: qué datos o acciones quedan expuestos.
- Si ya lo has publicado en algún sitio, indícalo (ayuda a priorizar).

## Qué esperar

| Plazo   | Acción                                    |
| ------- | ----------------------------------------- |
| 72 h    | Acuse de recibo y valoración inicial      |
| 7 días  | Plan de corrección o plan de publicación  |
| 30 días | Publicación del aviso y de la corrección  |

Las correcciones se desarrollan en una rama privada y se fusionan en `main`
con los tests y el gate (`scripts/verificar.ps1`) en verde. El aviso de
seguridad se publica cuando la corrección esté desplegada.

## Datos de demostración

Este repositorio **no contiene datos reales de personas, empresas ni operaciones
contables**. Todo el contenido educativo (empresa demo, clientes, proveedores,
asientos y ejercicios) es **ficticio** y se genera con
`scripts/seed_demo.py`. Si ves un NIF, un correo o un nombre que parezca real,
es un error: repórtalo como incidencia de seguridad.

## Buenas prácticas para quien despliega la aplicación

- Define `SECRET_KEY` con al menos 32 caracteres aleatorios (nunca en el
  repositorio).
- En producción, `ALLOWED_ORIGINS` no puede ser `*`.
- `PASSWORD_RESET_MODE=email` en producción: el modo `dev` está desactivado
  automáticamente cuando `ENVIRONMENT=production` o `RENDER=true`.
- Sirve la aplicación detrás de HTTPS: las cabeceras `Strict-Transport-Security`
  y la CSP sólo se activan en producción.
