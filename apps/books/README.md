# Books

Book and audiobook tracking/ingest stack.

- **Profile:** `books`
- **Category:** books
- **Status:** active

## Run

From the repository root:

```sh
cp apps/books/.env.example apps/books/.env
# edit apps/books/.env, then:
docker compose --profile books up -d
```

## Routing

- `BOOKS_HOSTNAME` — public hostname (default `books.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/books/.env`.

| Variable | Default / notes |
| --- | --- |
| `BOOKS_HOSTNAME` | `books.<DOMAIN>` |
