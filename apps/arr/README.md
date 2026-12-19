# Arr Stack

VPN-routed download, torrent, and indexer stack anchored by Gluetun.

- **Profile:** `arr`
- **Category:** downloads
- **Status:** active

## Run

From the repository root:

```sh
cp apps/arr/.env.example apps/arr/.env
# edit apps/arr/.env, then:
docker compose --profile arr up -d
```

## Routing

- `ARR_QBT_HOSTNAME` — public hostname (default `qbt.<DOMAIN>`), served through GoDoxy.
- `ARR_QUI_HOSTNAME` — public hostname (default `qui.<DOMAIN>`), served through GoDoxy.
- `ARR_PROWLARR_HOSTNAME` — public hostname (default `prowlarr.<DOMAIN>`), served through GoDoxy.
- `ARR_TRAWL_HOSTNAME` — public hostname (default `trawl.<DOMAIN>`), served through GoDoxy.
- `ARR_MOUSE_HOSTNAME` — public hostname (default `mouse.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/arr/.env`.

| Variable | Default / notes |
| --- | --- |
| `ARR_QBT_HOSTNAME` | `qbt.<DOMAIN>` |
| `ARR_QUI_HOSTNAME` | `qui.<DOMAIN>` |
| `ARR_PROWLARR_HOSTNAME` | `prowlarr.<DOMAIN>` |
| `ARR_TRAWL_HOSTNAME` | `trawl.<DOMAIN>` |
| `ARR_MOUSE_HOSTNAME` | `mouse.<DOMAIN>` |
| `MOUSEHOLE_ALLOWED_HOSTS` |  |
| `MOUSEHOLE_ALLOWED_ORIGINS` |  |
| `MOUSEHOLE_AUTH_PASSWORD` | secret — generate a value |
| `QUI__OIDC_CLIENT_ID` |  |
| `QUI__OIDC_CLIENT_SECRET` | secret — generate a value |
| `QUI__OIDC_DISABLE_BUILT_IN_LOGIN` |  |
| `QUI__OIDC_ENABLED` |  |
| `QUI__OIDC_ISSUER` |  |
| `QUI__OIDC_REDIRECT_URL` |  |
| `WIREGUARD_ADDRESSES` |  |
| `WIREGUARD_PRESHARED_KEY` | secret — generate a value |
| `WIREGUARD_PRIVATE_KEY` | secret — generate a value |

## Ports

Published (loopback): `10399:10399`, `127.0.0.1:18080:8080`, `127.0.0.1:9696:9696`, `5010:5010`, `8080:8080`
