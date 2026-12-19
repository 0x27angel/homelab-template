# TinySearch

Local web-retrieval MCP server (SearXNG search → scrape → local ONNX rerank) shared by TinyWebUI and Hermes. Trialled to measure token efficiency against the default web_search/web_extract toolchain.

- **Profile:** `tinysearch`
- **Category:** ai
- **Status:** experimental

## Run

From the repository root:

```sh
cp apps/tinysearch/.env.example apps/tinysearch/.env
# edit apps/tinysearch/.env, then:
docker compose --profile tinysearch up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/tinysearch/.env`.

## Ports

Published (loopback): `127.0.0.1:18000:8000`
