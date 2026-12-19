# Dockhand

Docker management UI.

- **Profile:** `dockhand`
- **Category:** admin
- **Status:** active

## Run

From the repository root:

```sh
cp apps/dockhand/.env.example apps/dockhand/.env
# edit apps/dockhand/.env, then:
docker compose --profile dockhand up -d
```

## Routing

- `DOCKHAND_HOSTNAME` — public hostname (default `dockhand.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/dockhand/.env`.

| Variable | Default / notes |
| --- | --- |
| `DOCKHAND_HOSTNAME` | `dockhand.<DOMAIN>` |
