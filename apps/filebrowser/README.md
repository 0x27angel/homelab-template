# Filebrowser

Web file manager for homelab storage.

- **Profile:** `filebrowser`
- **Category:** files
- **Status:** active

## Run

From the repository root:

```sh
cp apps/filebrowser/.env.example apps/filebrowser/.env
# edit apps/filebrowser/.env, then:
docker compose --profile filebrowser up -d
```

## Routing

- `FILEBROWSER_HOSTNAME` — public hostname (default `files.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/filebrowser/.env`.

| Variable | Default / notes |
| --- | --- |
| `FILEBROWSER_HOSTNAME` | `files.<DOMAIN>` |
| `FILEBROWSER_ADMIN_PASSWORD` | secret — generate a value |
