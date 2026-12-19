# Bookorbit

Book tracking and reading management service.

- **Profile:** `bookorbit`
- **Category:** books
- **Status:** active

## Run

From the repository root:

```sh
cp apps/bookorbit/.env.example apps/bookorbit/.env
# edit apps/bookorbit/.env, then:
docker compose --profile bookorbit up -d
```

## Routing

- `BOOKORBIT_HOSTNAME` — public hostname (default `orbit.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/bookorbit/.env`.

| Variable | Default / notes |
| --- | --- |
| `BOOKORBIT_HOSTNAME` | `orbit.<DOMAIN>` |
| `APP_IMAGE` |  |
| `APP_PORT` |  |
| `APP_URL` |  |
| `BOOKS_HOST_PATH` |  |
| `BOOK_REQUEST_ENCRYPTION_KEY` | secret — generate a value |
| `CLIENT_URL` |  |
| `JWT_SECRET` | secret — generate a value |
| `POSTGRES_DB` |  |
| `POSTGRES_PASSWORD` | secret — generate a value |
| `POSTGRES_USER` |  |
| `SETUP_BOOTSTRAP_TOKEN` | secret — generate a value |

## Ports

Published (loopback): `127.0.0.1:13000:3000`
