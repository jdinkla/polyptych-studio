# Polyptych Web UI

A browser front end for the Polyptych pipelines: upload a source document, pick a
pipeline + visual style + image options, generate, and watch the images appear.

It is a thin, honest wrapper around the existing CLI — the backend shells out to
`uv run polyptych <pipeline> …` for every run, so preset expansion, defaults, and
`manifest.yaml` behave exactly as they do on the command line. The web layer never
re-implements pipeline logic and never handles API keys (the subprocess inherits
them from the server's environment).

## Architecture

```
web/                     React 19 + Vite 7 + TypeScript + Biome + Vitest (this dir)
  src/
    api.ts               typed fetch client + SSE helper
    pages/               Compose, Job (live log + gallery), Jobs (history)
    components/          Dropzone, StylePicker, Lightbox
src/polyptych/server/  FastAPI backend (in the Python package)
  options.py             discovers pipelines / presets / styles from repo config
  jobs.py                subprocess job manager + SSE progress
  routes.py              /api/* endpoints
  main.py                app factory + `polyptych serve` entry; serves built SPA
build/web/               Vite production build (served by the backend; gitignored)
```

In **dev**, Vite serves the SPA on `WEB_PORT` (3500) and proxies `/api` to the
FastAPI backend on `MIDDLEWARE_PORT` (4500). In **production** (`just web-build`),
the SPA is built into `build/web/` and served directly by `polyptych serve`.

## Quick start

From the repo root:

```bash
just web-install      # npm install (first time)
just serve            # runs backend + Vite together → open http://localhost:3500
```

Single-process / production-style (no Node at runtime):

```bash
just web-build        # build SPA into build/web
just serve-backend    # open http://localhost:4500
```

## API

| Method | Path | Purpose |
|--------|------|---------|
| GET  | `/api/options` | pipelines, image/pipeline presets, styles, providers, sizes… |
| POST | `/api/jobs` | multipart: `file` + `config` (JSON) → starts a run |
| GET  | `/api/jobs` | list runs from this server session |
| GET  | `/api/jobs/{id}` | status + resolved manifest + generated images |
| POST | `/api/jobs/{id}/cancel` | cancel a running job; kills the whole process group (SIGKILL). Returns the updated `JobSummary` with `status: "cancelled"`. 409 if the job is not running; 404 if unknown. |
| GET  | `/api/jobs/{id}/events` | SSE stream of pipeline stdout |
| GET  | `/api/jobs/{id}/files/{path}` | serve a generated image / file |
| GET  | `/api/assets/{path}` | serve style-transfer thumbnails (read-only) |

### Job statuses

`JobStatus` is one of: `queued`, `running`, `done`, `error`, `cancelled`.

- `cancelled` — set when `POST /api/jobs/{id}/cancel` is called on a running job. The state is persisted in `job.json` and survives a server restart.
- `error` — also used when a job exceeds its maximum duration (see **Job timeout** below).

### Job timeout

Every job has a configurable maximum wall-clock runtime. On expiry the subprocess process group is killed and the job is marked `error` with a message describing the timeout.

Set `JOB_TIMEOUT_SECONDS` in the server's environment to override the default (14 400 s / 4 hours). Set to `0` to disable the timeout entirely.

### Concurrent job limit

The server caps how many jobs may be queued or running at once; `POST /api/jobs` returns HTTP 429 with a descriptive message (shown in the Compose form) when the cap is reached. Finished, failed, and cancelled jobs do not count toward the limit.

Set `JOB_MAX_CONCURRENT` in the server's environment to override the default (3). Set to `0` to disable the cap entirely.

## Notes

- Each run writes into `generated/_web/<id>/` (gitignored) along with a small
  `job.json` snapshot. The registry is rebuilt from disk on startup, so restarting
  the backend is non-destructive — the Runs list and finished galleries survive
  (jobs from before persistence are reconstructed from `manifest.yaml` + images).
- `just serve-backend` runs without autoreload. Use `just serve-backend-dev` only
  when editing backend code — a reload mid-run orphans the active subprocess.
- Generating images calls the real image provider and **costs API credits** — the
  same as running the CLI directly.
- Dev commands: `just web lint`, `just web typecheck`, `just web test`, `just web check`.
```
