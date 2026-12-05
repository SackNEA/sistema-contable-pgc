# Classic Apunte — imagen de producción para centros educativos e instituciones.
#
# Construir:  docker build -t classic-apunte:latest .
# Ejecutar:   docker run --rm -p 8000:8000 -e SECRET_KEY=... classic-apunte:latest
#
# La imagen es ligera (python:3.13-slim), no incluye herramientas de build
# ni cliente de base de datos, y la aplicación NUNCA se ejecuta como root.

FROM python:3.13-slim

# Sin .pyc, sin caché de pip y salida de logs sin bloqueos.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Runtime mínimo:
#  - ca-certificates: los certificados raíz del sistema (HTTPS con Groq,
#    descargas de la PWA). No viene en las imágenes "slim".
#  - libpq: NO hace falta. "psycopg2-binary" incluye su propia copia de
#    libpq dentro del wheel, así que no hace falta libpq-dev ni gcc.
RUN apt-get update \
    && apt-get install --no-install-recommends --yes ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Primero las dependencias: la capa se reutiliza mientras no cambien las
# versiones fijadas de requirements.txt.
COPY requirements.txt ./
RUN pip install --no-cache-dir --requirement requirements.txt

# Usuario sin privilegios. La aplicación corre siempre como appuser.
RUN groupadd --system --gid 1001 appgroup \
    && useradd --system --uid 1001 --gid appgroup --home-dir /app --shell /usr/sbin/nologin appuser

# Código de la aplicación (el .dockerignore deja fuera todo lo demás).
COPY --chown=appuser:appgroup main.py ./
COPY --chown=appuser:appgroup app/ ./app/
COPY --chown=appuser:appgroup frontend/ ./frontend/
COPY --chown=appuser:appgroup data/ ./data/
COPY --chown=appuser:appgroup scripts/ ./scripts/

USER appuser

# Valores por defecto seguros: en producción la aplicación exige una
# SECRET_KEY de 32 caracteres o más y desactiva /docs.
ENV ENVIRONMENT=production \
    PORT=8000

EXPOSE 8000

# Healthcheck sin instalar curl: usa urllib de la biblioteca estándar.
# Usa "/ping" (no consulta la base de datos) para que un arranque lento de
# PostgreSQL no provoque reinicios en bucle del contenedor.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os,sys,urllib.request; u='http://127.0.0.1:'+os.environ.get('PORT','8000')+'/ping'; sys.exit(0 if urllib.request.urlopen(u,timeout=4).status==200 else 1)"]

# El puerto se puede sobrescribir con la variable de entorno PORT.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
