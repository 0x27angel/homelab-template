# TURN Credentials

Metered TURN credential broker for Haven voice.

- **Profile:** `turn-credentials`
- **Category:** chat
- **Status:** parked

## Run

From the repository root:

```sh
cp apps/turn-credentials/.env.example apps/turn-credentials/.env
# edit apps/turn-credentials/.env, then:
docker compose --profile turn-credentials up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/turn-credentials/.env`.

| Variable | Default / notes |
| --- | --- |
| `CREDENTIAL_LABEL` | secret — generate a value |
| `CREDENTIAL_TTL_SECONDS` | secret — generate a value |
| `METERED_APP` |  |
| `METERED_CREDENTIAL_API_KEY` | secret — generate a value |
| `METERED_SECRET_KEY` | secret — generate a value |
| `METERED_TURN_PASSWORD` | secret — generate a value |
| `METERED_TURN_USERNAME` |  |
| `PORT` |  |
| `ROTATE_AT_SECONDS` |  |

## Ports

Published (loopback): `127.0.0.1:8099:8080`
