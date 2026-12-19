# Monicahq MCP

MCP server (jimternet/monicahq-mcp) giving agents read/write access to classic Monica CRM via HTTP /mcp on 127.0.0.1:8085. 177 tools.

- **Profile:** `monicahq-mcp`
- **Category:** crm
- **Status:** active

## Run

From the repository root:

```sh
cp apps/monicahq-mcp/.env.example apps/monicahq-mcp/.env
# edit apps/monicahq-mcp/.env, then:
docker compose --profile monicahq-mcp up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/monicahq-mcp/.env`.

| Variable | Default / notes |
| --- | --- |
| `MONICA_API_TOKEN` | secret — generate a value |
| `MONICA_API_URL` |  |

## Ports

Published (loopback): `127.0.0.1:8085:8080`
