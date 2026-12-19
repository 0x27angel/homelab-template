# Bg3Dash

Baldur’s Gate 3 companion dashboard.

- **Profile:** `bg3dash`
- **Category:** games
- **Status:** active

## Run

From the repository root:

```sh
cp apps/bg3dash/.env.example apps/bg3dash/.env
# edit apps/bg3dash/.env, then:
docker compose --profile bg3dash up -d
```

## Routing

- `BG3DASH_HOSTNAME` — public hostname (default `bg3.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/bg3dash/.env`.

| Variable | Default / notes |
| --- | --- |
| `BG3DASH_HOSTNAME` | `bg3.<DOMAIN>` |
