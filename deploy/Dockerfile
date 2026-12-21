# Public demo: frontend and API in one container, simulated data only, one private copy per visitor.
# Build from the repository root:  docker build -f deploy/Dockerfile -t adinsight-demo .
FROM node:20-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ANONYMIZED_TELEMETRY=False \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MALLOC_ARENA_MAX=2
WORKDIR /srv/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/data ./data
COPY backend/scripts ./scripts
COPY docs/eval/benchmark_v2.json /srv/docs/eval/benchmark_v2.json
COPY --from=web /web/dist /srv/web
RUN useradd --create-home --uid 1000 demo && mkdir -p /srv/demo && chown demo /srv/demo
USER demo
# Demo campaigns are prepared here, because a free host is too slow to simulate them on request.
RUN python scripts/seed_public_demo.py /srv/demo && cp /srv/demo/template.db /srv/demo/base.db
ENV PUBLIC_DEMO=true LLM_PROVIDER=mock EMBEDDING_PROVIDER=hash \
    DATABASE_URL=sqlite:////srv/demo/base.db CHROMA_DIR=/srv/demo/chroma \
    DEMO_TEMPLATE_DB=/srv/demo/template.db DEMO_SANDBOX_DIR=/tmp/adinsight-demo FRONTEND_DIST=/srv/web \
    PORT=10000
EXPOSE 10000
# One process: visitor copies are tracked in memory.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --limit-concurrency 60 --no-server-header"]
