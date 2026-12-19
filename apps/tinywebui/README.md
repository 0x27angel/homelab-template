# TinyWebUI

Lightweight chat front-end trialled side-by-side against Open WebUI, on the same Assistant agent backend. Kept only if it is measurably cheaper or faster to use.

- **Profile:** `tinywebui`
- **Category:** ai
- **Status:** experimental

## Run

From the repository root:

```sh
cp apps/tinywebui/.env.example apps/tinywebui/.env
# edit apps/tinywebui/.env, then:
docker compose --profile tinywebui up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/tinywebui/.env`.

| Variable | Default / notes |
| --- | --- |
| `OPENAI_API_KEY` | secret — generate a value |
| `TINYWEBUI_SESSION_SECRET` | secret — generate a value |
