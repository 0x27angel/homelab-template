# Searxng

Private metasearch service.

- **Profile:** `searxng`
- **Category:** search
- **Status:** active

## Run

From the repository root:

```sh
cp apps/searxng/.env.example apps/searxng/.env
# edit apps/searxng/.env, then:
docker compose --profile searxng up -d
```

## Routing

- `SEARXNG_HOSTNAME` — public hostname (default `search.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/searxng/.env`.

| Variable | Default / notes |
| --- | --- |
| `SEARXNG_HOSTNAME` | `search.<DOMAIN>` |
