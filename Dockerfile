FROM ghcr.io/astral-sh/uv:0.14.0 AS uv
FROM node:22-bookworm-slim AS node

FROM python:3.13-slim-bookworm
# Phông Noto để gắn phụ đề mọi thứ tiếng vào hình. Node.js để tải từ YouTube và chạy công cụ AI.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates fontconfig fonts-noto-core fonts-noto-cjk libgomp1 libstdc++6 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm

# Công cụ AI muốn có sẵn, ví dụ AI_TOOLS="@anthropic-ai/claude-code @openai/codex"
ARG AI_TOOLS=""
RUN if [ -n "$AI_TOOLS" ]; then npm install -g --no-audit --no-fund $AI_TOOLS && rm -rf /root/.npm; fi

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never uv sync --locked
COPY LICENSE ./
COPY subbridge subbridge

# Mọi thứ cần giữ lại (cài đặt, model, phụ đề, đăng nhập công cụ AI) nằm trong /data.
RUN useradd --uid 1000 --no-create-home --home-dir /data/home app && mkdir -p /data/home && chown -R app /data
USER app
VOLUME /data
ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=/app PYTHONUNBUFFERED=1 HOME=/data/home \
    DATA_DIR=/data ENV_FILE=/data/.env LOCAL_HOST=host.docker.internal
EXPOSE 8766
STOPSIGNAL SIGINT
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD ["python", "-c", "import sys; from subbridge.web import running; sys.exit(not running(8766))"]
ENTRYPOINT ["python", "-m", "subbridge"]
CMD ["web", "--host", "0.0.0.0"]
