# Radicale

CalDAV/CardDAV server for personal and shared calendars.

- **Profile:** `radicale`
- **Category:** productivity
- **Status:** active

## Run

From the repository root:

```sh
cp apps/radicale/.env.example apps/radicale/.env
# edit apps/radicale/.env, then:
docker compose --profile radicale up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/radicale/.env`.

## Ports

Published (loopback): `5232:5232`

It is excluded from GoDoxy routing. Create `apps/radicale/config/users` with bcrypt htpasswd entries (for example with `htpasswd -B`) before relying on it; the example rights file uses an account named `agent` and a collection under `owner/shared`, which you should adapt to your accounts.
