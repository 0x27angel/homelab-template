# Immich

Photo and video backup service with Postgres, Redis, and machine-learning sidecar.

- **Profile:** `immich`
- **Category:** photos
- **Status:** active

## Run

From the repository root:

```sh
cp apps/immich/.env.example apps/immich/.env
# edit apps/immich/.env, then:
docker compose --profile immich up -d
```

## Routing

- `IMMICH_HOSTNAME` — public hostname (default `photos.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/immich/.env`.

| Variable | Default / notes |
| --- | --- |
| `IMMICH_HOSTNAME` | `photos.<DOMAIN>` |
| `ANTHROPIC_API_KEY` | secret — generate a value |
| `DB_PASSWORD` | secret — generate a value |
| `DB_USERNAME` |  |
