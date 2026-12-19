# Bentopdf

Browser-based PDF utility service.

- **Profile:** `bentopdf`
- **Category:** utility
- **Status:** active

## Run

From the repository root:

```sh
cp apps/bentopdf/.env.example apps/bentopdf/.env
# edit apps/bentopdf/.env, then:
docker compose --profile bentopdf up -d
```

## Routing

- `BENTOPDF_HOSTNAME` — public hostname (default `pdf.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/bentopdf/.env`.

| Variable | Default / notes |
| --- | --- |
| `BENTOPDF_HOSTNAME` | `pdf.<DOMAIN>` |
