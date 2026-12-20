# ik_llama.cpp

Local LLM inference and chat services.

- **Profile:** `llm`
- **Category:** ai
- **Status:** active

## Run

From the repository root:

```sh
cp apps/llm/.env.example apps/llm/.env
# edit apps/llm/.env, then:
docker compose --profile llm up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/llm/.env`.

| Variable | Default / notes |
| --- | --- |
| `BATCH_SIZE` |  |
| `CTX_SIZE` |  |
| `THREADS` |  |
| `THREADS_BATCH` |  |
| `UBATCH_SIZE` |  |

## Ports

Published (loopback): `18081:8080`

No API key/auth is configured by default; keep this service on loopback and do not expose it through a proxy.
