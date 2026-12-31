# syntax=docker/dockerfile:1

FROM node:20-alpine AS frontend

WORKDIR /src

COPY apps/web/package.json apps/web/package-lock.json /src/apps/web/
RUN --mount=type=cache,target=/root/.npm cd apps/web && npm ci --no-audit --no-fund

COPY apps/web /src/apps/web
COPY plugins /src/plugins
COPY vendor /src/vendor

ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL

RUN cd apps/web && npm run build


FROM python:3.12-slim AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app:/app/vendor/systutor-core:/app/vendor/systutor-core/src

RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 libpq5 nginx openssl \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /etc/nginx/sites-enabled/default

WORKDIR /app

# Las dependencias más pesadas (Playwright + Firefox) dependen solo de
# automation/requirements.txt, no del código del repo: se instalan primero para
# que cualquier cambio de código o de vendor/systutor-core reutilice la capa.
COPY automation/requirements.txt /app/automation/requirements.txt

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --upgrade pip \
    && pip install -r ./automation/requirements.txt \
    && python -m playwright install --with-deps firefox \
    && rm -rf /var/lib/apt/lists/*

# Editable con el código del kernel; si cambia solo esta capa rápida se invalida.
COPY vendor/systutor-core /app/vendor/systutor-core

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -e ./vendor/systutor-core httpx "psycopg[binary]" \
        "fastapi==0.165.0" "opentelemetry-api==1.45.3" "fpdf2>=2.8,<3" \
        "segno>=1.6,<2" \
        -r ./automation/requirements.txt

# Solo código de automation: nunca .env, state/ ni .venv en la imagen.
COPY plugins /app/plugins
COPY automation/*.py /app/automation/
COPY docker/app/init.py /app/docker/app/init.py
COPY docker/app/seed.json /app/docker/app/seed.json
COPY docker/app/entrypoint.sh /app/docker/app/entrypoint.sh
COPY scripts/bootstrap-env.py /app/scripts/bootstrap-env.py
COPY scripts/onboarding-deploy-check.py /app/scripts/onboarding-deploy-check.py
COPY docker/app/nginx.conf /etc/nginx/conf.d/default.conf

RUN chmod +x /app/docker/app/entrypoint.sh /app/scripts/bootstrap-env.py \
    && mkdir -p /app/storage

COPY --from=frontend /src/apps/web/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=5s --start-period=120s --retries=10 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1/api/v1/system/health', timeout=3)"

ENTRYPOINT ["/app/docker/app/entrypoint.sh"]
