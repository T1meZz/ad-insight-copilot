# Deployment & configuration

AdInsight Copilot runs locally: a FastAPI backend (port 8000) and a React frontend (Vite dev server on 5173, or nginx on 8080 with Docker). Data lives in SQLite and a ChromaDB folder under `backend/storage/`.

## 1. Local (recommended)

### Requirements

| Tool | Version | Why |
|---|---|---|
| Python | 3.11 or 3.12 | `chromadb` / `onnxruntime` wheels; 3.13+ may not have wheels yet |
| Node.js | 18+ (tested on 20) | Vite 5 |
| make | any | Optional shortcuts. Each target is a one-line command you can run by hand |

### Option A — venv

```bash
python3.12 -m venv .venv && source .venv/bin/activate
cp .env.example .env
make install
make dev
```

### Option B — conda (how it was developed)

```bash
conda create -y -n adinsight -c conda-forge python=3.12 nodejs=20
conda activate adinsight
cp .env.example .env
make install
make dev
```

`make dev` starts both servers. Ctrl+C stops both. To run them separately:

```bash
make backend    # uvicorn on 127.0.0.1:8000
make frontend   # Vite on localhost:5173, proxies /api to :8000
```

**First start:**
- **Embedding model.** With `EMBEDDING_PROVIDER=local`, ChromaDB downloads `all-MiniLM-L6-v2` (~80 MB) into `~/.cache/chroma/`. That happens once; afterwards it runs offline. If the download fails, the app still starts; knowledge-base search reports "unavailable" until it succeeds. `EMBEDDING_PROVIDER=hash` avoids the download, at clearly lower retrieval quality.
- **Database and knowledge base.** The SQLite schema is created automatically, and the 18 built-in documents are indexed.

## 2. Docker

```bash
cp .env.example .env
docker compose up --build
```

- Frontend: <http://localhost:8080> (nginx serves the build and proxies `/api`).
- Backend: <http://localhost:8000/docs>.
- Volumes: `adinsight-data` holds the DB and vector index; `embedding-cache` holds the MiniLM model so it downloads only once.

> **Not verified:** Docker was not available on the machine this was built on, so the compose setup is written carefully but **untested**. If something fails, the local setup above is the tested path.

To put a demo on the internet, use the separate image described in [PUBLIC_DEMO.md](PUBLIC_DEMO.md). The setup above has no sign-in and no visitor separation.

## 3. Configuration (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock`, `anthropic`, or `openai_compat` |
| `LLM_MODEL` | `mock-template-v1` | Model name. For `anthropic`, a mock name falls back to `claude-opus-5-5` |
| `LLM_API_KEY` | — | Provider key. Never sent to the browser, logged, or stored in the DB |
| `LLM_BASE_URL` | — | For OpenAI-compatible servers, e.g. `http://localhost:11434/v1` (Ollama) |
| `LLM_TIMEOUT_S` | `60` | Per request (the SDKs retry transient errors) |
| `LLM_EFFORT` | `medium` | Anthropic `output_config.effort` (`low` … `max`) |
| `LLM_REFUSAL_FALLBACK` | `true` | Anthropic server-side fallback when a model declines (supported models only) |
| `LLM_TEMPERATURE` | `0.2` | OpenAI-compatible only (current Claude models reject sampling parameters) |
| `LLM_JSON_MODE` | `true` | OpenAI-compatible `response_format=json_object`. Set `false` if your server rejects it |
| `EMBEDDING_PROVIDER` | `local` | `local` (MiniLM) or `hash` (offline fallback) |
| `DATABASE_URL` | `backend/storage/adinsight.db` | SQLAlchemy URL |
| `CHROMA_DIR` | `backend/storage/chroma` | Vector index folder |
| `CONNECTOR_BACKOFF_S` | `0.2` | First retry delay for connector calls; doubles each time |
| `SYNC_SCHEDULER_ENABLED` | `false` | Runs scheduled, read-only data sync inside the API process. Keep one API process if you enable it |

### Switching to a real model

**Anthropic:**

```bash
LLM_PROVIDER=anthropic
LLM_MODEL=claude-opus-5-5
LLM_API_KEY=...        # or leave empty and use ANTHROPIC_API_KEY / `ant auth login`
```

**OpenAI-compatible (example: local Ollama):**

```bash
LLM_PROVIDER=openai_compat
LLM_MODEL=qwen2.5:14b
LLM_BASE_URL=http://localhost:11434/v1
LLM_API_KEY=ollama
```

Restart the backend, then check the connection with `POST /api/llm/test` (or watch the top-bar badge change from "Mock LLM" to the model name). Run **AI Evaluation** to compare against the Mock baseline.

## 4. Maintenance commands

| Command | Effect |
|---|---|
| `make test` | Backend pytest with coverage + frontend Vitest |
| `make build` | Production frontend build (`frontend/dist`) |
| `make eval-benchmark` | V2 benchmark → `docs/eval/benchmark_v2.json` |
| `make reset` | **Deletes** `backend/storage` (datasets, campaigns, rounds, strategy memory, reviews, reports, evaluation runs, vector index). Source files are untouched; the next start rebuilds an empty app |
| `make demo-data` | Regenerates the synthetic CSV and its ground truth (deterministic, seed 20260101) |
| `make eval-detection` | 20-seed held-out detection evaluation → `docs/eval/anomaly_detection_eval.json` |
| `make eval-retrieval` | Retrieval evaluation with MiniLM → `docs/eval/retrieval_eval_local.json` |

## 5. Upgrading from 0.1

Update the code, run `make install`, and start the app. The new tables are created on the first start. V1 tables and data are not changed. To keep a backup, stop the app and copy `backend/storage/` first. No new dependencies or required settings.

In Docker, the Benchmark page shows no stored full run, because `docs/` is not part of the image.

## 6. Security notes

- API keys live only in `.env` (git-ignored) and backend memory. `/api/settings/llm` reports whether a key is set, never the key (tested).
- The app has no authentication and is meant to run on `localhost`. Don't expose port 8000 or 8080 publicly without adding auth.
- Uploaded files are parsed in memory and limited to 20 MB / 100,000 rows. Knowledge-base uploads are limited to 1 MB of UTF-8 text.
