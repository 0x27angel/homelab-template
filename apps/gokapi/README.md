# Gokapi

Self-hosted file sharing (Forceu/Gokapi) at file.example.com.

- **Profile:** `gokapi`
- **Category:** utility
- **Status:** active

## Run

From the repository root:

```sh
cp apps/gokapi/.env.example apps/gokapi/.env
# edit apps/gokapi/.env, then:
docker compose --profile gokapi up -d
```

## Routing

- `GOKAPI_HOSTNAME` — public hostname (default `file.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/gokapi/.env`.

| Variable | Default / notes |
| --- | --- |
| `GOKAPI_HOSTNAME` | `file.<DOMAIN>` |
