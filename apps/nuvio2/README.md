# Nuvio Web trial (alphasquare)

Alphasquare NuvioWeb PWA client (browser + five same-origin bridges) as a trial instance beside nuvio.example.com; server-side media relays disabled.

- **Profile:** `nuvio2`
- **Category:** media
- **Status:** experimental

## Run

From the repository root:

```sh
cp apps/nuvio2/.env.example apps/nuvio2/.env
# edit apps/nuvio2/.env, then:
docker compose --profile nuvio2 up -d
```

## Routing

- `NUVIO2_HOSTNAME` — public hostname (default `nuvio2.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/nuvio2/.env`.

| Variable | Default / notes |
| --- | --- |
| `NUVIO2_HOSTNAME` | `nuvio2.<DOMAIN>` |
| `MDBLIST_CLIENT_ID` |  |
| `NUVIO_SUPABASE_ANON_KEY` | secret — generate a value |
| `NUVIO_SUPABASE_FALLBACK_URL` |  |
| `NUVIO_SUPABASE_URL` |  |
| `NUVIO_WEB_PUSH_PRIVATE_KEY` | secret — generate a value |
| `NUVIO_WEB_PUSH_PUBLIC_KEY` | secret — generate a value |
| `NUVIO_WEB_PUSH_SUBJECT` |  |
| `OIDC_CLIENT_ID` |  |
| `OIDC_CLIENT_SECRET` | secret — generate a value |
| `PROBE_MODE` |  |
| `REMUX_MODE` |  |
| `TRAKT_CLIENT_ID` |  |
| `TRAKT_CLIENT_SECRET` | secret — generate a value |
| `TRAKT_REDIRECT_URI` |  |
| `TRANSCODE_ACCESS` |  |
| `TRANSCODE_MODE` |  |
| `TRANSCODE_TOKEN` | secret — generate a value |
