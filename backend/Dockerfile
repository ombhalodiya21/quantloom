# Multi-architecture (linux/amd64, linux/arm64) hardened Python 3.11-slim backend image
FROM python:3.11.11-slim@sha256:081075da77b2b55c23c088251026fb69a7b2bf92471e491ff5fd75c192fd38e5 AS builder
WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-cache-dir --upgrade "pip>=25.0" "setuptools>=84.1.0" wheel && \
    pip install --no-cache-dir -r requirements.txt

FROM python:3.11.11-slim@sha256:081075da77b2b55c23c088251026fb69a7b2bf92471e491ff5fd75c192fd38e5 AS runner
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

ARG APT_SECURITY_EPOCH=2026-12-14

RUN echo "${APT_SECURITY_EPOCH}" >/dev/null && \
    apt-get update && \
    apt-get dist-upgrade -y --no-install-recommends && \
    rm -rf /var/lib/apt/lists/* /usr/local/lib/python3.11/ensurepip && \
    groupadd --system --gid 1001 quantloom && \
    useradd --system --uid 1001 --gid quantloom --home /app quantloom && \
    mkdir -p /app/data /app/logs /app/config && \
    chown -R quantloom:quantloom /app

COPY --from=builder /opt/venv /opt/venv
RUN /opt/venv/bin/python -m pip uninstall -y pip setuptools wheel || true && \
    /usr/local/bin/python -m pip uninstall -y pip setuptools wheel || true && \
    rm -rf /opt/venv/lib/python3.11/site-packages/setuptools* /opt/venv/lib/python3.11/site-packages/pip* /opt/venv/lib/python3.11/site-packages/wheel* /opt/venv/lib/python3.11/site-packages/pkg_resources* \
           /usr/local/lib/python3.11/site-packages/setuptools* /usr/local/lib/python3.11/site-packages/pip* /usr/local/lib/python3.11/site-packages/wheel* /usr/local/lib/python3.11/site-packages/pkg_resources* /usr/local/lib/python3.11/site-packages/_distutils_hack*
COPY --chown=quantloom:quantloom alembic.ini ./alembic.ini
COPY --chown=quantloom:quantloom alembic ./alembic
COPY --chown=quantloom:quantloom app ./app

USER quantloom
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
  CMD python -c "import sys, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4); sys.exit(0 if r.status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
