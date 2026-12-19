# Cloudflared

Cloudflare Tunnel connector for homelab ingress. Routes *.example.com to the homelab Godoxy edge.

- **Profile:** `cloudflared`
- **Category:** ingress
- **Status:** active

## Run

From the repository root:

```sh
cp apps/cloudflared/.env.example apps/cloudflared/.env
# edit apps/cloudflared/.env, then:
docker compose --profile cloudflared up -d
```

## Environment

Global settings come from the repository root `.env`. This app's own file is `apps/cloudflared/.env`.

| Variable | Default / notes |
| --- | --- |
| `CLOUDFLARED_TUNNEL_TOKEN` | secret — generate a value |
