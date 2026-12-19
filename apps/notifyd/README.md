# notifyd

Policy gateway for the ntfy notification plane; dedupe, quiet hours, cap, digest.

- **Profile:** `notifyd`
- **Category:** notifications
- **Status:** active

## Run

From the repository root:

```sh
cp apps/notifyd/.env.example apps/notifyd/.env
# edit apps/notifyd/.env, then:
docker compose --profile notifyd up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/notifyd/.env`.

| Variable | Default / notes |
| --- | --- |
| `EMIT_TOKEN` | secret — generate a value |
| `HA_NOTIFY_SERVICE` |  |
| `HA_TOKEN` | secret — generate a value |
| `HA_URL` |  |
| `NTFY_TOKEN` | secret — generate a value |
