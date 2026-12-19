# Memos

Self-hosted memo and note timeline (usememos/memos).

- **Profile:** `memos`
- **Category:** productivity
- **Status:** active

## Run

From the repository root:

```sh
cp apps/memos/.env.example apps/memos/.env
# edit apps/memos/.env, then:
docker compose --profile memos up -d
```

## Routing

- `MEMOS_HOSTNAME` — public hostname (default `memos.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/memos/.env`.

| Variable | Default / notes |
| --- | --- |
| `MEMOS_HOSTNAME` | `memos.<DOMAIN>` |
