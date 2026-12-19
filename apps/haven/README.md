# Haven

Self-hosted private chat (Discord alternative) at chat.example.com.

- **Profile:** `haven`
- **Category:** chat
- **Status:** active

## Run

From the repository root:

```sh
cp apps/haven/.env.example apps/haven/.env
# edit apps/haven/.env, then:
docker compose --profile haven up -d
```

## Routing

- `HAVEN_HOSTNAME` — public hostname (default `chat.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/haven/.env`.

| Variable | Default / notes |
| --- | --- |
| `HAVEN_HOSTNAME` | `chat.<DOMAIN>` |
| `JWT_SECRET` | secret — generate a value |
| `OIDC_CLIENT_ID` |  |
| `OIDC_CLIENT_SECRET` | secret — generate a value |
