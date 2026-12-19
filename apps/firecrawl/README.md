# Firecrawl

Self-hosted scraping, crawling, and markdown extraction API for agent web research.

- **Profile:** `firecrawl`
- **Category:** tools
- **Status:** active

## Run

From the repository root:

```sh
cp apps/firecrawl/.env.example apps/firecrawl/.env
# edit apps/firecrawl/.env, then:
docker compose --profile firecrawl up -d
```

## Routing

- `FIRECRAWL_HOSTNAME` — public hostname (default `firecrawl.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/firecrawl/.env`.

| Variable | Default / notes |
| --- | --- |
| `FIRECRAWL_HOSTNAME` | `firecrawl.<DOMAIN>` |
| `BULL_AUTH_KEY` | secret — generate a value |
| `OPENAI_API_KEY` | secret — generate a value |
| `OPENAI_BASE_URL` |  |
| `POSTGRES_PASSWORD` | secret — generate a value |

## Ports

Published (loopback): `127.0.0.1:3002:3002`
