# Beszel

Lightweight system and container monitoring.

- **Profile:** `beszel`
- **Category:** monitoring
- **Status:** active

## Run

From the repository root:

```sh
cp apps/beszel/.env.example apps/beszel/.env
# edit apps/beszel/.env, then:
docker compose --profile beszel up -d
```

## Routing

- `BESZEL_HOSTNAME` — public hostname (default `beszel.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/beszel/.env`.

| Variable | Default / notes |
| --- | --- |
| `BESZEL_HOSTNAME` | `beszel.<DOMAIN>` |
| `BESZEL_KEY` | secret — generate a value |
| `TOKEN` | secret — generate a value |

## Ports

Published (loopback): `127.0.0.1:8090:8090`
