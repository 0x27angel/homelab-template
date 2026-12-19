# Vaultwarden

Self-hosted Bitwarden-compatible password manager containing high-value personal secrets.

- **Profile:** `vaultwarden`
- **Category:** security
- **Status:** active

## Run

From the repository root:

```sh
cp apps/vaultwarden/.env.example apps/vaultwarden/.env
# edit apps/vaultwarden/.env, then:
docker compose --profile vaultwarden up -d
```

## Routing

- `VAULTWARDEN_HOSTNAME` — public hostname (default `vw.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/vaultwarden/.env`.

| Variable | Default / notes |
| --- | --- |
| `VAULTWARDEN_HOSTNAME` | `vw.<DOMAIN>` |
| `ADMIN_TOKEN` | secret — generate a value |
| `LOG_LEVEL` |  |
