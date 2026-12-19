# Sherlock

Username search across 400+ social networks (Sherlock Project CLI) behind a thin stdlib-only web wrapper.

- **Profile:** `sherlock`
- **Category:** utility
- **Status:** active

## Run

From the repository root:

```sh
cp apps/sherlock/.env.example apps/sherlock/.env
# edit apps/sherlock/.env, then:
docker compose --profile sherlock up -d
```

## Routing

- `SHERLOCK_HOSTNAME` — public hostname (default `sherlock.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/sherlock/.env`.

| Variable | Default / notes |
| --- | --- |
| `SHERLOCK_HOSTNAME` | `sherlock.<DOMAIN>` |
