# Public demo

A version that is safe to put on the internet: simulated data, no language model, no keys, no uploads, and a private temporary copy of the data for every visitor.

**Status:** prepared, not deployed. The application was run and tested in this mode on macOS. The container image has not been built yet, because the author's machine has no Docker. The GitHub workflow "Demo image" builds and checks it.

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

## Limits

| Setting | Value |
|---|---|
| Visitors with their own copy | 15 on Render (`DEMO_MAX_VISITORS`) |
| Idle time | 60 minutes (`DEMO_IDLE_MINUTES`) |
| Requests per visitor | 240 a minute |
| Request size, copy size | 256 KB, 40 MB |
| Refused | Uploads, knowledge-base changes, evaluation and benchmark runs, model connection test, scheduled sync |

The server does not start in demo mode if a language model or an API key is configured.

**Measured on macOS:** 250 MB of memory after start, about 410 MB after 15 visitors each opened every round and ran a new analysis at the same time. No request failed, and the slowest took 2.9 seconds. Render's free CPU is much slower, so expect several seconds for steps such as "Analyze".

## Remaining risks

- Anyone can take up places by opening many sessions. The demo then loses other visitors' changes, not more than that.
- Text typed by a visitor stays in their copy until it is deleted. The page asks visitors not to enter client data.
- Render keeps its own access logs, which include IP addresses.
