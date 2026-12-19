# Monica (classic)

Classic Monica CRM (monica:4.1.2).

- **Profile:** `monicaclassic`
- **Category:** crm
- **Status:** active

## Run

From the repository root:

```sh
cp apps/monicaclassic/.env.example apps/monicaclassic/.env
# edit apps/monicaclassic/.env, then:
docker compose --profile monicaclassic up -d
```

## Routing

- `MONICACLASSIC_HOSTNAME` — public hostname (default `monica.<DOMAIN>`), served through GoDoxy.

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/monicaclassic/.env`.

| Variable | Default / notes |
| --- | --- |
| `MONICACLASSIC_HOSTNAME` | `monica.<DOMAIN>` |
| `ADMIN_PASSWORD` | secret — generate a value |
| `APP_DEBUG` |  |
| `APP_ENV` |  |
| `APP_KEY` | secret — generate a value |
| `APP_URL` |  |
| `DB_CONNECTION` |  |
| `DB_DATABASE` |  |
| `DB_HOST` |  |
| `DB_PASSWORD` | secret — generate a value |
| `DB_PORT` |  |
| `DB_USERNAME` |  |
| `MYSQL_DATABASE` |  |
| `MYSQL_PASSWORD` | secret — generate a value |
| `MYSQL_ROOT_PASSWORD` | secret — generate a value |
| `MYSQL_USER` |  |
