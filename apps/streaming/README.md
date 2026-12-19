# Streaming

Streaming stack.

- **Profile:** `streaming`
- **Category:** media
- **Status:** active

## Run

From the repository root:

```sh
cp apps/streaming/.env.example apps/streaming/.env
# edit apps/streaming/.env, then:
docker compose --profile streaming up -d
```

## Routing

- `STREAMING_AIOSTREAMS_HOSTNAME` — public hostname (default `aiostreams.<DOMAIN>`), served through GoDoxy.
- `STREAMING_AIOMETADATA_HOSTNAME` — public hostname (default `aiometadata.<DOMAIN>`), served through GoDoxy.
- `STREAMING_COMET_HOSTNAME` — public hostname (default `comet.<DOMAIN>`), served through GoDoxy.
- `STREAMING_STREMTHRU_HOSTNAME` — public hostname (default `stremthru.<DOMAIN>`), served through GoDoxy.
- `STREAMING_WATCHLY_HOSTNAME` — public hostname (default `watchly.<DOMAIN>`), served through GoDoxy.
- `STREAMING_AIOMANAGER_HOSTNAME` — public hostname (default `aiomanager.<DOMAIN>`), served through GoDoxy.
- `STREAMING_POSTERS_HOSTNAME` — public hostname (default `posters.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/streaming/.env`.

| Variable | Default / notes |
| --- | --- |
| `STREAMING_AIOSTREAMS_HOSTNAME` | `aiostreams.<DOMAIN>` |
| `STREAMING_AIOMETADATA_HOSTNAME` | `aiometadata.<DOMAIN>` |
| `STREAMING_COMET_HOSTNAME` | `comet.<DOMAIN>` |
| `STREAMING_STREMTHRU_HOSTNAME` | `stremthru.<DOMAIN>` |
| `STREAMING_WATCHLY_HOSTNAME` | `watchly.<DOMAIN>` |
| `STREAMING_AIOMANAGER_HOSTNAME` | `aiomanager.<DOMAIN>` |
| `STREAMING_POSTERS_HOSTNAME` | `posters.<DOMAIN>` |
| `ACCESS_KEY` | secret — generate a value |
| `ADDON_PASSWORD` | secret — generate a value |
| `ADMIN_DASHBOARD_PASSWORD` | secret — generate a value |
| `ADMIN_KEY` | secret — generate a value |
| `AIOM_SYNC_KEY` | secret — generate a value |
| `AIOSTREAMS_AUTH` |  |
| `AIOSTREAMS_OIDC_CLIENT_ID` |  |
| `AIOSTREAMS_OIDC_CLIENT_SECRET` | secret — generate a value |
| `AIOSTREAMS_OIDC_ENABLED` |  |
| `AIOSTREAMS_OIDC_GROUP_PERMISSIONS` |  |
| `AIOSTREAMS_OIDC_ISSUER` |  |
| `AIOSTREAMS_OIDC_SCOPES` |  |
| `AIOSTREAMS_OIDC_USERNAME_PREFIX` |  |
| `AUTH_REQUIRE_SIGNIN` |  |
| `DATABASE_URL` |  |
| `DEFAULT_TORBOX_API_KEY` | secret — generate a value |
| `ENCRYPTION_KEY` | secret — generate a value |
| `FANART_API` |  |
| `FORCED_SERVICE_CREDENTIALS` | secret — generate a value |
| `GEMINI_API_KEY` | secret — generate a value |
| `INTERNAL_CHAIN_SECRET` | secret — generate a value |
| `MDBLIST_API_KEY` | secret — generate a value |
| `OIDC_CLIENT_ID` |  |
| `OIDC_CLIENT_SECRET` | secret — generate a value |
| `OIDC_ENABLED` |  |
| `OIDC_GROUP_PERMISSIONS` |  |
| `OIDC_ISSUER` |  |
| `POSTGRES_PASSWORD` | secret — generate a value |
| `PROWLARR_API_KEY` | secret — generate a value |
| `RPDB_API` |  |
| `RPDB_API_KEY` | secret — generate a value |
| `SECRET_KEY` | secret — generate a value |
| `SIMKL_CLIENT_ID` |  |
| `SIMKL_CLIENT_SECRET` | secret — generate a value |
| `STREMTHRU_AUTH` |  |
| `STREMTHRU_STORE_AUTH` |  |
| `TMDB_ACCESS_TOKEN` | secret — generate a value |
| `TMDB_API` |  |
| `TMDB_API_KEY` | secret — generate a value |
| `TOKEN_SALT` | secret — generate a value |
| `TRUST_PROXY_HOPS` |  |
| `TVDB_API_KEY` | secret — generate a value |
