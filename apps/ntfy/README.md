# Ntfy

Push notification service.

- **Profile:** `ntfy`
- **Category:** notifications
- **Status:** active

## Run

From the repository root:

```sh
cp apps/ntfy/.env.example apps/ntfy/.env
# edit apps/ntfy/.env, then:
docker compose --profile ntfy up -d
```

## Routing

- `NTFY_HOSTNAME` — public hostname (default `ntfy.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/ntfy/.env`.

| Variable | Default / notes |
| --- | --- |
| `NTFY_HOSTNAME` | `ntfy.<DOMAIN>` |
