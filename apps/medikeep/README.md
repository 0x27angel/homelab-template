# Medikeep

Medical records application.

- **Profile:** `medikeep`
- **Category:** health
- **Status:** active

## Run

From the repository root:

```sh
cp apps/medikeep/.env.example apps/medikeep/.env
# edit apps/medikeep/.env, then:
docker compose --profile medikeep up -d
```

## Routing

- `MEDIKEEP_HOSTNAME` — public hostname (default `medikeep.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/medikeep/.env`.

| Variable | Default / notes |
| --- | --- |
| `MEDIKEEP_HOSTNAME` | `medikeep.<DOMAIN>` |
| `ALLOW_PRIVATE_INTEGRATION_URLS` |  |
| `DB_PASSWORD` | secret — generate a value |
| `POSTGRES_PASSWORD` | secret — generate a value |
| `SECRET_KEY` | secret — generate a value |
