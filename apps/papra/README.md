# Papra

Minimalistic document archiving and management platform.

- **Profile:** `papra`
- **Category:** productivity
- **Status:** active

## Run

From the repository root:

```sh
cp apps/papra/.env.example apps/papra/.env
# edit apps/papra/.env, then:
docker compose --profile papra up -d
```

## Routing

- `PAPRA_HOSTNAME` — public hostname (default `papra.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/papra/.env`.

| Variable | Default / notes |
| --- | --- |
| `PAPRA_HOSTNAME` | `papra.<DOMAIN>` |
| `AI_DEFAULT_MODEL` |  |
| `AI_IS_ENABLED` |  |
| `AUTH_SECRET` | secret — generate a value |
| `AUTO_TAGGING_ENABLED` |  |
| `OLLAMA_BASE_URL` |  |
| `PAPRA_CUSTOM_OAUTH_PROVIDERS` |  |
