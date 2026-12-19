# EverShelf

Pantry-of-record: stock, expiry, waste tracking, and internal shopping list with Mealie bridge.

- **Profile:** `evershelf`
- **Category:** household
- **Status:** experimental

## Run

From the repository root:

```sh
cp apps/evershelf/.env.example apps/evershelf/.env
# edit apps/evershelf/.env, then:
docker compose --profile evershelf up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/evershelf/.env`.

| Variable | Default / notes |
| --- | --- |
| `AI_ENABLED` |  |
| `AI_PROVIDER` |  |
| `API_TOKEN` | secret — generate a value |
| `BACKUP_ENABLED` |  |
| `BACKUP_RETENTION_DAYS` |  |
| `GEMINI_API_KEY` | secret — generate a value |
| `MEALIE_API_TOKEN` | secret — generate a value |
| `MEALIE_CACHE_SYNC_DAYS` |  |
| `MEALIE_OFFLINE` |  |
| `MEALIE_URL` |  |

## Ports

Published (loopback): `127.0.0.1:8091:80`, `127.0.0.1:8092:8787`
