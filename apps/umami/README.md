# Umami

Privacy-friendly web analytics.

- **Profile:** `umami`
- **Category:** analytics
- **Status:** active

## Run

From the repository root:

```sh
cp apps/umami/.env.example apps/umami/.env
# edit apps/umami/.env, then:
docker compose --profile umami up -d
```

## Routing

- `UMAMI_HOSTNAME` — public hostname (default `umami.<DOMAIN>`), served through GoDoxy.
- `UMAMI_STATS_HOSTNAME` — public hostname (default `stats.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/umami/.env`.

| Variable | Default / notes |
| --- | --- |
| `UMAMI_HOSTNAME` | `umami.<DOMAIN>` |
| `UMAMI_STATS_HOSTNAME` | `stats.<DOMAIN>` |
| `POSTGRES_PASSWORD` | secret — generate a value |
| `POSTGRES_USER` |  |
