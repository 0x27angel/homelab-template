# Git Forge (Forgejo)

Self-hosted git forge (Forgejo).

- **Profile:** `forgejo`
- **Category:** dev
- **Status:** active

## Run

From the repository root:

```sh
cp apps/forgejo/.env.example apps/forgejo/.env
# edit apps/forgejo/.env, then:
docker compose --profile forgejo up -d
```

## Routing

- `FORGEJO_HOSTNAME` — public hostname (default `git.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/forgejo/.env`.

| Variable | Default / notes |
| --- | --- |
| `FORGEJO_HOSTNAME` | `git.<DOMAIN>` |
| `FORGEJO_ADMIN_PASSWORD` | secret — generate a value |
| `FORGEJO__database__PASSWD` | secret — generate a value |
| `FORGEJO__security__INTERNAL_TOKEN` | secret — generate a value |
| `FORGEJO__security__SECRET_KEY` | secret — generate a value |
| `GITHUB_PAT` |  |
| `POSTGRES_PASSWORD` | secret — generate a value |

## Ports

Published (loopback): `127.0.0.1:2222:22`, `127.0.0.1:3000:3000`
