# PS5Upload

PS5Upload engine and web UI for a jailbroken PS5; also serves the MCP endpoint Hermes uses to drive the console.

- **Profile:** `ps5upload`
- **Category:** gaming
- **Status:** active

## Run

From the repository root:

```sh
cp apps/ps5upload/.env.example apps/ps5upload/.env
# edit apps/ps5upload/.env, then:
docker compose --profile ps5upload up -d
```

## Environment

Host networking is required for LAN discovery. Set `PS5_ADDR` and `PS5UPLOAD_ALLOW_IP` in `apps/ps5upload/.env`; the stack is excluded from GoDoxy routing.

Global settings come from the repository root `.env`. This app's own file is `apps/ps5upload/.env`.
