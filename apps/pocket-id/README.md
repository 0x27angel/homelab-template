# Pocket ID

OIDC identity provider used by Godoxy and protected homelab applications.

- **Profile:** `pocket-id`
- **Category:** identity
- **Status:** active

## Run

From the repository root:

```sh
cp apps/pocket-id/.env.example apps/pocket-id/.env
# edit apps/pocket-id/.env, then:
docker compose --profile pocket-id up -d
```

## Routing

- `POCKET_ID_HOSTNAME` — public hostname (default `id.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/pocket-id/.env`.

| Variable | Default / notes |
| --- | --- |
| `POCKET_ID_HOSTNAME` | `id.<DOMAIN>` |
| `ENCRYPTION_KEY` | secret — generate a value |
| `STATIC_API_KEY` | secret — generate a value |
