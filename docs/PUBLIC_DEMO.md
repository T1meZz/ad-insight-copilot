# Public demo

A version that is safe to put on the internet: simulated data, no language model, no keys, and a private temporary copy of the data for every visitor. Visitors can upload a small file for a first analysis.

**Status:** live at <https://ad-insight-copilot.onrender.com> since 2026-12-21. All checks in `deploy/smoke_test.py` pass there. One full test round took about 9 seconds of waiting in total.

The live service uses Render's Python runtime in Frankfurt, not the Docker image or `render.yaml` described below. The mode is the same. Its commands:

- Build: `pip install -r backend/requirements.txt && npm --prefix frontend ci --include=dev && npm --prefix frontend run build && python backend/scripts/seed_public_demo.py .demo && cp .demo/template.db .demo/base.db`
- Start: `cd backend && PUBLIC_DEMO=true LLM_PROVIDER=mock LLM_API_KEY= EMBEDDING_PROVIDER=hash DATABASE_URL=sqlite:///../.demo/base.db CHROMA_DIR=../.demo/chroma DEMO_TEMPLATE_DB=../.demo/template.db DEMO_SANDBOX_DIR=/tmp/adinsight-demo FRONTEND_DIST=../frontend/dist DEMO_MAX_VISITORS=15 ANONYMIZED_TELEMETRY=False OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MALLOC_ARENA_MAX=2 python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --limit-concurrency 60 --no-server-header`

Auto-deploy is off. Use **Manual Deploy** after a change to `main`.

## Deploy on Render

Render's free plan is enough. Checked in its documentation on 2026-12-21: 512 MB of memory, 0.1 CPU, and the service sleeps after 15 minutes without traffic. Waking up takes about a minute.

1. Open a pull request with these files. The **Demo image** check builds the container and tests it with 512 MB of memory.
2. Merge when the check is green.
3. Sign in to [Render](https://dashboard.render.com) and connect the GitHub repository.
4. Choose **New**, **Blueprint**, and select the repository. Render reads `render.yaml`. Check that the plan is **Free**, then apply.
5. When the service is live, check it from your computer:

```bash
python3 deploy/smoke_test.py https://YOUR-SERVICE.onrender.com
```

6. Add the address to the README and to the repository's **About** box.

Deploys are manual (`autoDeployTrigger: "off"`), so a push to `main` does not change the demo. The region is Singapore and cannot be changed after creation. Access from mainland China has not been tested.

## Any other Docker host

```bash
docker build -f deploy/Dockerfile -t adinsight-demo .
docker run --rm -p 10000:10000 --memory 512m adinsight-demo
```

Run one instance only: visitor copies are tracked inside the process. Put HTTPS in front and pass `X-Forwarded-Proto`. Docker Spaces on Hugging Face need a paid plan.

## How visitors are separated

- Opening the page sets a random cookie. The first data request copies the prepared database for that cookie.
- Every request uses only that copy. It is deleted after 60 idle minutes, when the visitor resets it, or when the service restarts.
- If all places are taken, the visitor who has been idle longest loses their copy.

## Uploads

Visitors can upload CSV under Overview, and CSV or JSON under Business Setup. The file is read, checked and stored only in that visitor's copy. It is deleted with the copy, also when nobody visits: every health check removes idle copies. `sample-campaign.csv` is a synthetic file for trying it.

| Protection | Value |
|---|---|
| File size, rows, columns | 2 MB, 20,000, 200 |
| Campaigns, days covered | 50, 800 |
| Uploads per visitor | 40 an hour, one processed at a time on the server |
| Excel | Refused: a small workbook can unpack to gigabytes |
| Parser | Row by row with fixed width. pandas does not guess the format, because malformed files made it use 700 MB or never finish |

A results page never treats text from a file as HTML. Uploaded campaigns cannot run changes: they get a diagnosis, proposed strategies and before-and-after comparisons.

## Limits

| Setting | Value |
|---|---|
| Visitors with their own copy | 15 on Render (`DEMO_MAX_VISITORS`) |
| Idle time | 60 minutes (`DEMO_IDLE_MINUTES`) |
| Requests per visitor | 240 a minute |
| Request size without a file, copy size | 256 KB, 40 MB |
| Refused | Knowledge-base changes, evaluation and benchmark runs, model connection test, scheduled sync |

The server does not start in demo mode if a language model or an API key is configured.

**Measured on macOS:** 250 MB of memory after start, about 410 MB after 15 visitors each opened every round and ran a new analysis at the same time. No request failed, and the slowest took 2.9 seconds. With eight visitors uploading files of 17,280 rows at the same time, the peak was 427 MB and nothing failed.

## Remaining risks

- Anyone can take up places by opening many sessions. The demo then loses other visitors' changes, not more than that.
- Uploaded files and typed text pass through Render and stay on its disk until the copy is deleted. There is no sign-in, so the page asks visitors to remove names and confidential details first. It is not a place for client data.
- Render keeps its own access logs, which include IP addresses.
