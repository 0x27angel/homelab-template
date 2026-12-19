# Karakeep

Bookmark manager with AI tagging.

- **Profile:** `karakeep`
- **Category:** knowledge
- **Status:** active

## Run

From the repository root:

```sh
cp apps/karakeep/.env.example apps/karakeep/.env
# edit apps/karakeep/.env, then:
docker compose --profile karakeep up -d
```

## Routing

- `KARAKEEP_HOSTNAME` — public hostname (default `karakeep.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/karakeep/.env`.

| Variable | Default / notes |
| --- | --- |
| `KARAKEEP_HOSTNAME` | `karakeep.<DOMAIN>` |
| `ANTHROPIC_API_KEY` | secret — generate a value |
| `DISABLE_PASSWORD_AUTH` | secret — generate a value |
| `INFERENCE_ENABLE_AUTO_SUMMARIZATION` |  |
| `INFERENCE_JOB_TIMEOUT_SEC` |  |
| `INFERENCE_TEXT_MODEL` |  |
| `KARAKEEP_VERSION` |  |
| `MEILISEARCH_MASTER_KEY` | secret — generate a value |
| `NEXTAUTH_SECRET` | secret — generate a value |
| `NEXTAUTH_URL` |  |
| `OAUTH_ALLOW_DANGEROUS_EMAIL_ACCOUNT_LINKING` |  |
| `OAUTH_CLIENT_ID` |  |
| `OAUTH_CLIENT_SECRET` | secret — generate a value |
| `OAUTH_PROVIDER_NAME` |  |
| `OAUTH_WELLKNOWN_URL` |  |
| `OPENAI_API_KEY` | secret — generate a value |
| `OPENAI_BASE_URL` |  |
