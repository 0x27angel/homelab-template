# Whispercpp

Local speech-to-text service.

- **Profile:** `whispercpp`
- **Category:** ai
- **Status:** active

## Run

From the repository root:

```sh
cp apps/whispercpp/.env.example apps/whispercpp/.env
# edit apps/whispercpp/.env, then:
docker compose --profile whispercpp up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/whispercpp/.env`.
