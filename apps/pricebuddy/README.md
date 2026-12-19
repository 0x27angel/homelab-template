# Pricebuddy

Price tracking application and scraper.

- **Profile:** `pricebuddy`
- **Category:** shopping
- **Status:** active

## Run

From the repository root:

```sh
cp apps/pricebuddy/.env.example apps/pricebuddy/.env
# edit apps/pricebuddy/.env, then:
docker compose --profile pricebuddy up -d
```

## Routing

- `PRICEBUDDY_HOSTNAME` — public hostname (default `prices.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/pricebuddy/.env`.

| Variable | Default / notes |
| --- | --- |
| `PRICEBUDDY_HOSTNAME` | `prices.<DOMAIN>` |
| `APP_USER_EMAIL` |  |
| `APP_USER_PASSWORD` | secret — generate a value |
| `DB_PASSWORD` | secret — generate a value |
| `MYSQL_PASSWORD` | secret — generate a value |
| `MYSQL_ROOT_PASSWORD` | secret — generate a value |
