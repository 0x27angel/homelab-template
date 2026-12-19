# Setup

One-click Nuvio provisioning for members: eight API calls behind Pocket ID, with a Setup receipt so a re-run updates the same accounts instead of duplicating them.

- **Profile:** `setup`
- **Category:** media
- **Status:** experimental

## Run

From the repository root:

```sh
cp apps/setup/.env.example apps/setup/.env
# edit apps/setup/.env, then:
docker compose --profile setup up -d
```

## Routing

- `SETUP_HOSTNAME` — public hostname (default `setup.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/setup/.env`.

| Variable | Default / notes |
| --- | --- |
| `SETUP_HOSTNAME` | `setup.<DOMAIN>` |
| `AIOM_ADMIN_KEY` | secret — generate a value |
| `AIOM_BASE` |  |
| `AIOM_PUBLIC_BASE` |  |
| `AIO_ACCESS_KEY` | secret — generate a value |
| `AIO_BASE` |  |
| `AIO_SHARED_BACKUP_URL` |  |
| `AIO_SHARED_URL` |  |
| `INTERNAL_CHAIN_SECRET` | secret — generate a value |
| `MANAGER_BASE` |  |
| `NUVIO_SUPABASE_ANON_KEY` | secret — generate a value |
| `NUVIO_SUPABASE_URL` |  |
| `OIDC_CLIENT_ID` |  |
| `OIDC_CLIENT_SECRET` | secret — generate a value |
| `OWNER_MDBLIST_KEY` | secret — generate a value |
| `POSTERS_URL` |  |
| `SETUP_SECRET` | secret — generate a value |
| `TMDB_KEY` | secret — generate a value |
| `TVDB_KEY` | secret — generate a value |
| `WATCHLY_BASE` |  |

`SETUP_ADMIN_HOSTS` is a root-`.env` Compose variable used as the expected Host header for the admin page; it defaults to `setup.<DOMAIN>`.
