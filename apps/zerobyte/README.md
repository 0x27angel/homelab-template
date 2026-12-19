# Zerobyte

Backup automation service for homelab data and restore workflows.

- **Profile:** `zerobyte`
- **Category:** backup
- **Status:** active

## Run

From the repository root:

```sh
cp apps/zerobyte/.env.example apps/zerobyte/.env
# edit apps/zerobyte/.env, then:
docker compose --profile zerobyte up -d
```

## Routing

- `ZEROBYTE_HOSTNAME` — public hostname (default `backup.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/zerobyte/.env`.

| Variable | Default / notes |
| --- | --- |
| `ZEROBYTE_HOSTNAME` | `backup.<DOMAIN>` |
| `APP_SECRET` | secret — generate a value |
| `B2_ACCOUNT_ID` |  |
| `B2_ACCOUNT_KEY` | secret — generate a value |
| `BASE_URL` |  |
| `ZB_API_KEY` | secret — generate a value |
