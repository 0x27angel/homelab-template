# Scrutiny

SMART disk health monitoring with historical trends and real-world failure thresholds.

- **Profile:** `scrutiny`
- **Category:** system
- **Status:** active

## Run

From the repository root:

```sh
cp apps/scrutiny/.env.example apps/scrutiny/.env
# edit apps/scrutiny/.env, then:
docker compose --profile scrutiny up -d
```

## Routing

- `SCRUTINY_HOSTNAME` — public hostname (default `disks.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/scrutiny/.env`.

| Variable | Default / notes |
| --- | --- |
| `SCRUTINY_HOSTNAME` | `disks.<DOMAIN>` |
