# Actualbudget

Personal finance and budgeting application.

- **Profile:** `actualbudget`
- **Category:** finance
- **Status:** active

## Run

From the repository root:

```sh
cp apps/actualbudget/.env.example apps/actualbudget/.env
# edit apps/actualbudget/.env, then:
docker compose --profile actualbudget up -d
```

## Routing

- `ACTUALBUDGET_HOSTNAME` — public hostname (default `budget.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/actualbudget/.env`.

| Variable | Default / notes |
| --- | --- |
| `ACTUALBUDGET_HOSTNAME` | `budget.<DOMAIN>` |
