# Pyclaw Dashboard Web

Thin browser UI over the Pyclaw FastAPI control plane.

## Views

- Runs list from `GET /runs`
- Run creation through `POST /runs`
- Run cancellation through `POST /runs/{run_id}/cancel`
- Run search and status filtering
- Timeline replay from `GET /runs/{run_id}/events`
- Live timeline stream from `GET /runs/{run_id}/events/stream`
- Timeline event filtering
- Diff and log artifact panels from `GET /runs/{run_id}/artifacts`
- Repo insights panel shaped around a future `GET /runs/{run_id}/repo-insights` API
- Approval decisions through `POST /approvals/{approval_id}/decision`
- Health view from `GET /health`

The live stream uses `fetch` instead of `EventSource` so bearer-token auth can be sent in the `Authorization` header.

## Run Locally

Start the API first:

```bash
export PYCLAW_API_WORKSPACE_ROOTS="$PWD"
export PYCLAW_API_DB_PATH="$PWD/.execution_runtime/runtime.sqlite3"
export PYCLAW_API_BEARER_TOKEN="local-dev-token"
uv run --with uvicorn uvicorn apps.api.main:app --reload
```

Then start the dashboard:

```bash
cd apps/dashboard_web
npm install
npm run dev
```

Open the printed Vite URL and enter the API base URL and optional bearer token in the top bar.

`POST /runs` only enqueues work in the current API server. A separate worker/coordinator still has to claim and execute queued runs before the timeline meaningfully advances.

Repo insights intentionally do not derive state from timeline events or artifacts. Until the backend exposes `GET /runs/{run_id}/repo-insights`, the panel reports that the API is unavailable.
