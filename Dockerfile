# The demo web app (decision 35): build web/, then serve it and the API from FastAPI on $PORT (7860 if unset).
# No ARG lines: Render offers the service's secrets as build arguments, and none may end up in the image.
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
RUN useradd --create-home --uid 1000 app
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --group demo --no-install-project
COPY src/ src/
RUN uv sync --frozen --no-dev --group demo
COPY alembic.ini ./
COPY migrations/ migrations/
COPY bench/__init__.py bench/model.py bench/readme_tables.py bench/
COPY results/bench/setA-v1/summary.json results/bench/setA-v1/
COPY results/bench/setB-v2/summary_v2.json results/bench/setB-v2/
COPY server/ server/
COPY --from=web /web/dist web/dist
USER app
EXPOSE 7860
CMD ["sh", "server/start.sh"]
