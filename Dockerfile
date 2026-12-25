FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY helmet_ils ./helmet_ils
COPY scripts ./scripts

ENV PYTHONUNBUFFERED=1
ENV HELMET_HOST=0.0.0.0
ENV HELMET_DEPLOY_MODE=saas
ENV HELMET_DB_PATH=/tmp/helmet_library.db

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s \
  CMD python -c "import os, urllib.request; p=os.getenv('PORT') or os.getenv('HELMET_PORT') or '8080'; urllib.request.urlopen(f'http://127.0.0.1:{p}/healthz')"

CMD ["python", "-u", "-m", "helmet_ils.server"]
