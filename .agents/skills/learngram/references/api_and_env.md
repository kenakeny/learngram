# Learngram API, Environment & Startup Runbook

## Configuration Resolution Order

`scripts/learngram_skill.py` (and `learngram-mcp`) resolves settings in this order:
1. CLI flags: `--api-url <url>`, `--home <path>`
2. Environment variables: `LEARNGRAM_API_URL`, `LEARNGRAM_HOME`
3. User config file: `~/.learngram-skill.json` (written automatically by `scripts/install_skill.py`)
4. Defaults: `http://localhost:8000` and auto-detected repo root

## Starting Learngram Locally

If `health` fails, start Postgres and the FastAPI server from your Learngram repo:

```bash
docker compose -f db/docker-compose.yml up -d
uv run migrate
uv run --package learngram-api uvicorn learngram_api.main:app --reload --port 8000
```

Optional frontend (`http://localhost:3000`):

```bash
npm --prefix apps/web run dev
```

## Endpoint Map

| Method & Path | Purpose |
|---|---|
| `GET /health` | API + DB readiness (`503` when DB is unreachable) |
| `GET /feed` | Ranked/recent/random/saved feed with pagination |
| `GET /topics` | Topics with quality-filtered card & node counts |
| `GET /personas` | Personas with quality-filtered post counts |
| `GET /nodes/{slug}` | Concept detail, prerequisites, next concepts, related, cards, sources |
| `GET /search` | Full-text or hybrid (`mode=hybrid`) RRF search |
| `GET /quiz/next` | Due/unexplored concepts with cards, prerequisites, and source chunks |
| `GET /stats` | Learning progress, topic mastery, persona metrics |
| `GET /feedback/summary` | RLHF feedback aggregates and recent comments |
| `POST /ingest` | Multipart file upload (max 25 MB) |
| `POST /ingest/url` | SSRF-guarded URL ingestion |
| `GET /ingest` / `GET /ingest/{job_id}` | List or poll ingestion jobs |
| `POST /feedback` | Record `up` / `down` card rating + optional comment |
| `POST /cards/{card_id}/save` | Toggle card bookmark |
| `POST /interactions` | Record `view`, `linger`, `save`, `not_interested`, `go_deeper` |
