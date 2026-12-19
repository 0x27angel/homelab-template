# Hindsight

Self-hosted long-term memory for Hermes agents (knowledge graph + multi-strategy recall + reflect synthesis).

- **Profile:** `hindsight`
- **Category:** ai
- **Status:** active

## Run

From the repository root:

```sh
cp apps/hindsight/.env.example apps/hindsight/.env
# edit apps/hindsight/.env, then:
docker compose --profile hindsight up -d
```

## Routing

- `HINDSIGHT_HOSTNAME` — public hostname (default `memory.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/hindsight/.env`.

| Variable | Default / notes |
| --- | --- |
| `HINDSIGHT_HOSTNAME` | `memory.<DOMAIN>` |
| `HINDSIGHT_API_DATABASE_URL` |  |
| `HINDSIGHT_API_LLM_API_KEY` | secret — generate a value |
| `POSTGRES_PASSWORD` | secret — generate a value |

## Ports

Published (loopback): `127.0.0.1:8890:8888`, `127.0.0.1:8891:9999`
