# Mealie

Recipe and meal planning application.

- **Profile:** `mealie`
- **Category:** household
- **Status:** active

## Run

From the repository root:

```sh
cp apps/mealie/.env.example apps/mealie/.env
# edit apps/mealie/.env, then:
docker compose --profile mealie up -d
```

## Routing

- `MEALIE_HOSTNAME` — public hostname (default `mealie.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/mealie/.env`.

| Variable | Default / notes |
| --- | --- |
| `MEALIE_HOSTNAME` | `mealie.<DOMAIN>` |
| `OIDC_CLIENT_ID` |  |
| `OIDC_CLIENT_SECRET` | secret — generate a value |
| `OPENAI_API_KEY` | secret — generate a value |
