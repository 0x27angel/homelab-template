# SilverBullet

SilverBullet read/write viewer for the Obsidian brain vault at /opt/docker/data/silverbullet/brain.

- **Profile:** `silverbullet`
- **Category:** productivity
- **Status:** active

## Run

From the repository root:

```sh
cp apps/silverbullet/.env.example apps/silverbullet/.env
# edit apps/silverbullet/.env, then:
docker compose --profile silverbullet up -d
```

## Routing

- `SILVERBULLET_HOSTNAME` — public hostname (default `brain.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/silverbullet/.env`.

| Variable | Default / notes |
| --- | --- |
| `SILVERBULLET_HOSTNAME` | `brain.<DOMAIN>` |
| `SB_AUTH_TOKEN` | secret — generate a value |

## Ports

Published (loopback): `127.0.0.1:3011:3000`
