# CrowdSec

Intrusion detection and prevention system with web UI.

- **Profile:** `crowdsec`
- **Category:** security
- **Status:** active

## Run

From the repository root:

```sh
cp apps/crowdsec/.env.example apps/crowdsec/.env
# edit apps/crowdsec/.env, then:
docker compose --profile crowdsec up -d
```

## Routing

- `CROWDSEC_HOSTNAME` — public hostname (default `crowdsec.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/crowdsec/.env`.

| Variable | Default / notes |
| --- | --- |
| `CROWDSEC_HOSTNAME` | `crowdsec.<DOMAIN>` |
| `APPSEC_API_KEY` | secret — generate a value |

## Ports

Published (loopback): `127.0.0.1:6060:6060`, `127.0.0.1:7422:8080`, `127.0.0.1:7424:7424`
