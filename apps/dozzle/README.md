# Dozzle

Real-time Docker log viewer for homelab and VPS containers.

- **Profile:** `dozzle`
- **Category:** monitoring
- **Status:** active

## Run

From the repository root:

```sh
cp apps/dozzle/.env.example apps/dozzle/.env
# edit apps/dozzle/.env, then:
docker compose --profile dozzle up -d
```

## Routing

- `DOZZLE_HOSTNAME` — public hostname (default `dozzle.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/dozzle/.env`.

| Variable | Default / notes |
| --- | --- |
| `DOZZLE_HOSTNAME` | `dozzle.<DOMAIN>` |
