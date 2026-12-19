# Habitica MCP

Habitica MCP server (stdio-only) for an agent profile - task and habit access over the Habitica API; the agent attaches per session via docker exec, with no network surface.

- **Profile:** `habitica-mcp`
- **Category:** mcp
- **Status:** active

## Run

From the repository root:

```sh
cp apps/habitica-mcp/.env.example apps/habitica-mcp/.env
# edit apps/habitica-mcp/.env, then:
docker compose --profile habitica-mcp up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/habitica-mcp/.env`.
