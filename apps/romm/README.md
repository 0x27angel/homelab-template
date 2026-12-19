# RomM

Browser-play retro game library. EmulatorJS runs in the friend's browser; the server serves ROMs and metadata only.

- **Profile:** `romm`
- **Category:** media
- **Status:** active

## Run

From the repository root:

```sh
cp apps/romm/.env.example apps/romm/.env
# edit apps/romm/.env, then:
docker compose --profile romm up -d
```

## Routing

- `ROMM_HOSTNAME` — public hostname (default `retro.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/romm/.env`.

| Variable | Default / notes |
| --- | --- |
| `ROMM_HOSTNAME` | `retro.<DOMAIN>` |
| `DB_PASSWD` | secret — generate a value |
| `IGDB_CLIENT_ID` |  |
| `IGDB_CLIENT_SECRET` | secret — generate a value |
| `MARIADB_PASSWORD` | secret — generate a value |
| `MARIADB_ROOT_PASSWORD` | secret — generate a value |
| `OIDC_CLIENT_ID` |  |
| `OIDC_CLIENT_SECRET` | secret — generate a value |
| `ROMM_AUTH_SECRET_KEY` | secret — generate a value |
