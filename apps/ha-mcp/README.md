# HA-MCP

homeassistant-ai/ha-mcp.

- **Profile:** `ha-mcp`
- **Category:** mcp
- **Status:** active

## Run

From the repository root:

```sh
cp apps/ha-mcp/.env.example apps/ha-mcp/.env
# edit apps/ha-mcp/.env, then:
docker compose --profile ha-mcp up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/ha-mcp/.env`.

| Variable | Default / notes |
| --- | --- |
| `ENABLE_TOOL_SEARCH` |  |
| `ENABLE_WEBSOCKET` |  |
| `HOMEASSISTANT_TOKEN` | secret — generate a value |
| `HOMEASSISTANT_URL` |  |
| `LOG_LEVEL` |  |

## Ports

Published (loopback): `127.0.0.1:8086:8086`
