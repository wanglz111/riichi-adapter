FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM rust:1-bookworm AS native
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /build
COPY build_runtime.py fetch.py ./
ENV RUSTUP_TOOLCHAIN=stable
RUN uv run --no-project --python 3.12 --with cmake build_runtime.py

FROM python:3.12-slim-bookworm
WORKDIR /opt/riichi/adapter
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl git libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN uv pip install --system --no-cache --torch-backend cpu -r requirements.txt
COPY --from=native /build/runtime ./runtime
COPY *.py LICENSE NOTICE.md ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8765
HEALTHCHECK --interval=15s --timeout=5s --start-period=90s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz',timeout=3).read()"]
ENTRYPOINT ["python", "server.py", "--host", "0.0.0.0", "--models", "/data/models", "--key-file", "/data/api-key"]
