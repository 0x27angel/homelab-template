# example.com placeholder

Public, no-auth placeholder page for the bare domain example.com.

- **Profile:** `apex`
- **Category:** portal
- **Status:** active

## Run

From the repository root:

```sh
cp apps/apex/.env.example apps/apex/.env
# edit apps/apex/.env, then:
docker compose --profile apex up -d
```

## Routing

- `APEX_HOSTNAME` — public hostname (default `${DOMAIN}`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/apex/.env`.

| Variable | Default / notes |
| --- | --- |
| `APEX_HOSTNAME` | `${DOMAIN}` |
