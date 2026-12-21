# Grunden till EnergyWizard Lokal: Postgres och Python-paketen, utan appens egen kod.
# lokal.yml bygger den bara när den här filen eller smartbox/requirements.txt ändras, och en gång i månaden
# för säkerhetsuppdateringar. Däremellan återanvänds samma lager, så att Home Assistant bara hämtar det nya.
# Raderna följer ha-addon/smartbox/Dockerfile (tests/test_lokal.py säger till om originalet ändrar dem).
FROM python:3.11.18-slim-trixie@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
ARG PIP_ROOT_USER_ACTION=ignore
ARG PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
        postgresql postgresql-contrib git \
    && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir --only-binary=:all: --upgrade pip==26.3 setuptools==84.2.1 wheel==0.46.3
COPY smartbox/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && pip install --no-cache-dir fastapi "opentelemetry-api<1.46" "uvicorn[standard]" requests sqlalchemy \
        "psycopg[binary]" psycopg_pool pandas "numpy<2.4" PyYAML pymodbus pillow
