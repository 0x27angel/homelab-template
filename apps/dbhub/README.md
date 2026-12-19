# DBHub

bytebase/dbhub.

- **Profile:** `dbhub`
- **Category:** database
- **Status:** active

## Run

From the repository root:

```sh
cp apps/dbhub/.env.example apps/dbhub/.env
# edit apps/dbhub/.env, then:
docker compose --profile dbhub up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/dbhub/.env`.

| Variable | Default / notes |
| --- | --- |
| `BOOKORBIT_POSTGRES_DB` |  |
| `BOOKORBIT_POSTGRES_PASSWORD` | secret — generate a value |
| `BOOKORBIT_POSTGRES_USER` |  |

## Ports

Published (loopback): `127.0.0.1:8002:8002`
