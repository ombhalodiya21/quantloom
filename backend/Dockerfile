# Multi-architecture (linux/amd64, linux/arm64) hardened Python 3.11-slim backend image
FROM python:3.11.11-slim AS builder
WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --upgrade pip && \
    pip install -r requirements.txt

FROM python:3.11.11-slim AS runner
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

RUN groupadd --system --gid 1001 quantloom && \
    useradd --system --uid 1001 --gid quantloom --home /app quantloom && \
    mkdir -p /app/data /app/logs /app/config && \
    chown -R quantloom:quantloom /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=quantloom:quantloom alembic.ini ./alembic.ini
COPY --chown=quantloom:quantloom alembic ./alembic
COPY --chown=quantloom:quantloom app ./app

USER quantloom
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
  CMD python -c "import sys, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4); sys.exit(0 if r.status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
