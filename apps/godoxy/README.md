# Godoxy (homelab ingress)

Public ingress (TLS edge + OIDC gate) and Docker-label router. See compose.yaml.

- **Profile:** `godoxy`
- **Category:** ingress
- **Status:** active

## Run

From the repository root:

```sh
cp apps/godoxy/.env.example apps/godoxy/.env
# edit apps/godoxy/.env, then:
docker compose --profile core up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/godoxy/.env`.

| Variable | Default / notes |
| --- | --- |
| `CF_DNS_API_TOKEN` | secret — generate a value |
| `CF_TUNNEL_TOKEN` | secret — generate a value |
| `CROWDSEC_APPSEC_KEY` | secret — generate a value |
| `GODOXY_API_JWT_SECRET` | secret — generate a value |
| `GODOXY_API_PASSWORD` | secret — generate a value |
| `GODOXY_API_USER` |  |
| `GODOXY_OIDC_ALLOWED_GROUPS` |  |
| `GODOXY_OIDC_ALLOWED_USERS` |  |
| `GODOXY_OIDC_CLIENT_ID` |  |
| `GODOXY_OIDC_CLIENT_SECRET` | secret — generate a value |
| `GODOXY_OIDC_ISSUER_URL` |  |
| `MAXMIND_ACCOUNT_ID` |  |
| `MAXMIND_LICENSE_KEY` | secret — generate a value |
