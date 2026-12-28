# syntax=docker/dockerfile:1
# Build context: the repository root (docker compose sets it), so the image can include the
# frontend assets that the Django templates load.

FROM node:22-alpine AS assets
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Tailwind scans the templates for class names.
COPY backend/templates /src/backend/templates
COPY backend/salon/templates /src/backend/salon/templates
RUN npm run build

FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FRONTEND_DIST=/app/frontend-dist \
    DJANGO_STATIC_ROOT=/app/staticfiles
WORKDIR /app/backend
RUN groupadd --system app && useradd --system --gid app --home /app app
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=assets /src/frontend/dist /app/frontend-dist
RUN DJANGO_ALLOW_INSECURE_KEY=1 python manage.py collectstatic --noinput \
    && chmod +x docker-entrypoint.sh \
    && chown -R app:app /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz').status == 200 else 1)"
ENTRYPOINT ["./docker-entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--access-logfile", "-"]
