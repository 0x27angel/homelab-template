# F2dash

Fallout 2.

- **Profile:** `f2dash`
- **Category:** games
- **Status:** active

## Run

From the repository root:

```sh
cp apps/f2dash/.env.example apps/f2dash/.env
# edit apps/f2dash/.env, then:
docker compose --profile f2dash up -d
```

## Routing

- `F2DASH_HOSTNAME` — public hostname (default `f2.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/f2dash/.env`.

| Variable | Default / notes |
| --- | --- |
| `F2DASH_HOSTNAME` | `f2.<DOMAIN>` |
