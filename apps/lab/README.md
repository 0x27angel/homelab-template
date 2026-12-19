# Lab Tour

Placeholder one-page site served as static HTML; replace it with your own lab tour.

- **Profile:** `lab`
- **Category:** info
- **Status:** active

## Run

From the repository root:

```sh
cp apps/lab/.env.example apps/lab/.env
# edit apps/lab/.env, then:
docker compose --profile lab up -d
```

## Routing

- `LAB_HOSTNAME` — public hostname (default `lab.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/lab/.env`.

| Variable | Default / notes |
| --- | --- |
| `LAB_HOSTNAME` | `lab.<DOMAIN>` |
