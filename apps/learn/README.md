# Learn

Static host for self-hosted courses (Mermaid Diagrams, Super-Hermes) with OIDC auth.

- **Profile:** `learn`
- **Category:** learning
- **Status:** active

## Run

From the repository root:

```sh
cp apps/learn/.env.example apps/learn/.env
# edit apps/learn/.env, then:
docker compose --profile learn up -d
```

## Routing

- `LEARN_HOSTNAME` — public hostname (default `learn.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/learn/.env`.

| Variable | Default / notes |
| --- | --- |
| `LEARN_HOSTNAME` | `learn.<DOMAIN>` |
