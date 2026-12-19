# Lemmary

Document storage with OCR, AI metadata extraction and AI-assisted search. Serves a paperless-ngx-compatible API.

- **Profile:** `lemmary`
- **Category:** documents
- **Status:** active

## Run

From the repository root:

```sh
cp apps/lemmary/.env.example apps/lemmary/.env
# edit apps/lemmary/.env, then:
docker compose --profile lemmary up -d
```

## Routing

- `LEMMARY_HOSTNAME` — public hostname (default `lemmary.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/lemmary/.env`.

| Variable | Default / notes |
| --- | --- |
| `LEMMARY_HOSTNAME` | `lemmary.<DOMAIN>` |
| `AI_API_KEY` | secret — generate a value |
| `AI_MODEL` |  |
| `AI_SDK` |  |
| `AI_TIMEOUT_SEC` |  |
| `DEEP_SEARCH_LANGUAGES` |  |
| `OCR_SDK` |  |
| `OCR_TIMEOUT_SEC` |  |
| `SETUP_ADMIN_EMAIL` |  |
| `SETUP_ADMIN_PASSWORD` | secret — generate a value |
| `WORKER_CRON_EXPR` |  |
| `WORKER_TIMEOUT_SEC` |  |
