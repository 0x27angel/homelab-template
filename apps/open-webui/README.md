# Open WebUI

Personal multi-session chat front-end for the Assistant agent (Hermes OpenAI-compatible API).

- **Profile:** `open-webui`
- **Category:** ai
- **Status:** active

## Run

From the repository root:

```sh
cp apps/open-webui/.env.example apps/open-webui/.env
# edit apps/open-webui/.env, then:
docker compose --profile open-webui up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/open-webui/.env`.

| Variable | Default / notes |
| --- | --- |
| `OAUTH_CLIENT_ID` |  |
| `OAUTH_CLIENT_SECRET` | secret — generate a value |
| `OPENAI_API_KEY` | secret — generate a value |
| `WEBUI_SECRET_KEY` | secret — generate a value |
