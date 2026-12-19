# SparkyFitness

Family fitness, food, water, and health logging application with MCP integration.

- **Profile:** `sparkyfitness`
- **Category:** health
- **Status:** active

## Run

From the repository root:

```sh
cp apps/sparkyfitness/.env.example apps/sparkyfitness/.env
# edit apps/sparkyfitness/.env, then:
docker compose --profile sparkyfitness up -d
```

## Routing

- `SPARKYFITNESS_HOSTNAME` — public hostname (default `fit.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/sparkyfitness/.env`.

| Variable | Default / notes |
| --- | --- |
| `SPARKYFITNESS_HOSTNAME` | `fit.<DOMAIN>` |
| `ALLOW_PRIVATE_NETWORK_CORS` |  |
| `ANTHROPIC_API_KEY` | secret — generate a value |
| `BETTER_AUTH_SECRET` | secret — generate a value |
| `SPARKY_FITNESS_ADMIN_EMAIL` |  |
| `SPARKY_FITNESS_API_ENCRYPTION_KEY` | secret — generate a value |
| `SPARKY_FITNESS_APP_DB_PASSWORD` | secret — generate a value |
| `SPARKY_FITNESS_APP_DB_USER` |  |
| `SPARKY_FITNESS_DB_NAME` |  |
| `SPARKY_FITNESS_DB_PASSWORD` | secret — generate a value |
| `SPARKY_FITNESS_DB_USER` |  |
| `SPARKY_FITNESS_DISABLE_EMAIL_LOGIN` |  |
| `SPARKY_FITNESS_DISABLE_SIGNUP` |  |
| `SPARKY_FITNESS_EMAIL_FROM` |  |
| `SPARKY_FITNESS_EMAIL_HOST` |  |
| `SPARKY_FITNESS_EMAIL_PASS` | secret — generate a value |
| `SPARKY_FITNESS_EMAIL_PORT` |  |
| `SPARKY_FITNESS_EMAIL_SECURE` |  |
| `SPARKY_FITNESS_EMAIL_USER` |  |
| `SPARKY_FITNESS_EXTRA_TRUSTED_ORIGINS` |  |
| `SPARKY_FITNESS_FORCE_EMAIL_LOGIN` |  |
| `SPARKY_FITNESS_FRONTEND_URL` |  |
| `SPARKY_FITNESS_LOG_LEVEL` |  |
| `SPARKY_FITNESS_PUBLIC_API_DOCS` |  |

## Ports

Published (loopback): `127.0.0.1:3001:3001`, `127.0.0.1:3010:3010`
