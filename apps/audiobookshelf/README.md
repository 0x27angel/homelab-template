# Audiobookshelf

Audiobook and podcast library server.

- **Profile:** `audiobookshelf`
- **Category:** media
- **Status:** active

## Run

From the repository root:

```sh
cp apps/audiobookshelf/.env.example apps/audiobookshelf/.env
# edit apps/audiobookshelf/.env, then:
docker compose --profile audiobookshelf up -d
```

## Routing

- `AUDIOBOOKSHELF_HOSTNAME` — public hostname (default `shelf.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/audiobookshelf/.env`.

| Variable | Default / notes |
| --- | --- |
| `AUDIOBOOKSHELF_HOSTNAME` | `shelf.<DOMAIN>` |
