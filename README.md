# homelab-template

A container-first homelab template: **GoDoxy + Pocket ID OIDC** for ingress and
single sign-on, plus **63 self-hosted app stacks** enabled one profile at a
time. Everything runs on plain **Docker Compose** and a single `.env` — no
NixOS, no separate proxy, no cloud dependency beyond a domain and a DNS API
token.

Inspired by the layout of
[Viren070/docker-compose-template](https://github.com/Viren070/docker-compose-template)
(MIT; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).

## What's in the box

- **Core profile** — GoDoxy (TLS via ACME DNS-01, routing from Docker labels,
  OIDC gate via Pocket ID) and Pocket ID (passkey SSO provider).
- **63 app stacks / 117 services** — the catalogue is in
  [docs/services.md](docs/services.md). Each stack has `apps/<stack>/compose.yaml`,
  a `.env.example` and a README.
- **One profile per stack** — `COMPOSE_PROFILES=core` is the default; add a
  stack with `--profile <stack>`, or compose them.
- **Optional edge pieces** — a Cloudflare Tunnel connector and CrowdSec.

## Prerequisites

1. Docker Engine with the Compose plugin (tested on Compose v5).
2. A domain on Cloudflare. GoDoxy obtains a wildcard certificate with ACME
   DNS-01, so it needs a Cloudflare API token with **Zone → DNS → Edit**.
3. Ports 80 and 443 reachable on the host (or use the optional Cloudflare
   Tunnel below).
4. **Bootstrap safely:** keep 80/443 blocked at the network firewall (and do
   not create the wildcard DNS record yet) until the Pocket ID step below is
   complete. The Pocket ID first-run wizard is unauthenticated by design, and
   the `id` route is intentionally not behind OIDC because there is no OIDC
   provider until you finish it.

## Quick start

```sh
git clone https://github.com/0x27angel/homelab-template.git
cd homelab-template
cp .env.example .env
```

Edit `.env` and set `DOMAIN` and `ACME_EMAIL` (everything else has defaults).
Then configure the two core apps:

```sh
cp apps/godoxy/.env.example apps/godoxy/.env
cp apps/pocket-id/.env.example apps/pocket-id/.env
```

- **`apps/godoxy/.env`** — set `CF_DNS_API_TOKEN`, `GODOXY_API_USER`, and a
  generated `GODOXY_API_PASSWORD` (`openssl rand -hex 24`). These admin/API
  credentials are required for GoDoxy to start before OIDC exists. Leave the
  commented `GODOXY_OIDC_*` lines for step 4.
- **`apps/pocket-id/.env`** — set `ENCRYPTION_KEY`
  (`openssl rand -base64 32`).

Start the default profile:

```sh
docker compose up -d
```

GoDoxy requests the wildcard certificate and serves Pocket ID at
`https://id.<DOMAIN>`. **Do not open 80/443 or create the wildcard DNS record
until you have finished the Pocket ID section below.** To reach the wizard
privately, forward 443 to your workstation over SSH and add
`127.0.0.1 id.<DOMAIN>` to that workstation's hosts file, then open
`https://id.<DOMAIN>` while the tunnel is up. (ACME DNS-01 issues the
certificate without needing inbound HTTP.)

### Finish Pocket ID (one-time)

1. Open `https://id.<DOMAIN>` and complete the first-run wizard (create the
   admin user and add a passkey).
2. Create a group named `admin` and add yourself to it.
3. Create an OIDC client for GoDoxy:
   - confidential client;
   - callback URL: `https://*.<DOMAIN>/auth/callback`;
   - leave PKCE off.
4. Put the client credentials into `apps/godoxy/.env` (uncomment and fill):

   ```dotenv
   GODOXY_OIDC_ISSUER_URL=https://id.${DOMAIN}
   GODOXY_OIDC_CLIENT_ID=<client id>
   GODOXY_OIDC_CLIENT_SECRET=<client secret>
   GODOXY_OIDC_ALLOWED_GROUPS=admin
   GODOXY_OIDC_ALLOWED_USERS=
   GODOXY_OIDC_SCOPES=openid,profile,email,groups
   ```

5. Apply: `docker compose up -d --force-recreate godoxy`.

All application routes shipped in this repository carry the OIDC middleware
and allow only the `admin` group; the Pocket ID login route is the only ungated
app route. After step 5 you can open 80/443 and create the wildcard DNS record.
If you add a route later, include the OIDC middleware (copy a label from this
repository), and use `proxy.exclude: true` for internal-only services.

### Enable an app

```sh
cp apps/glance/.env.example apps/glance/.env    # edit it
docker compose --profile glance up -d
```

The app is then routed at `https://glance.<DOMAIN>` (set per-app `*_HOSTNAME`
to change it). To run several stacks at once, either pass several `--profile`
flags or set `COMPOSE_PROFILES=core,glance,...` in `.env`.

## Profiles

| Profile | Contents |
| --- | --- |
| `core` (default) | GoDoxy, Pocket ID |
| `<stack>` | that app stack (63 profiles; see [docs/services.md](docs/services.md)) |
| `all` | every service (useful for testing config) |

## Configuration

Global settings live in the root `.env`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `TZ` | `Etc/UTC` | Timezone applied to containers that read it |
| `DOMAIN` | `example.com` | Public domain (wildcard certificate + route suffix) |
| `PUID` / `PGID` | `1000` | Host uid/gid for images that accept them |
| `DOCKER_DIR` | `/opt/docker` | Host directory for compose-adjacent state |
| `DOCKER_DATA_DIR` | `${DOCKER_DIR}/data` | Host directory for persistent app data |
| `ACME_EMAIL` | `admin@example.com` | ACME account email |
| `COMPOSE_PROFILES` | `core` | Profiles started by a bare `docker compose up -d` |

Each app has its own `apps/<stack>/.env` (copied from `.env.example`): a
`<STACK>_HOSTNAME` (default `<alias>.${DOMAIN}`) plus the app's own variables.
Secrets are left blank; comments mark values to generate.

## Optional pieces

- **Cloudflare Tunnel** — if the host is not reachable on 80/443, set
  `CLOUDFLARED_TUNNEL_TOKEN` in `apps/cloudflared/.env` after creating a tunnel
  in the Cloudflare dashboard. Point its public hosts at
  `https://127.0.0.1:443` with *No TLS Verify* and origin server name
  `godoxy.<DOMAIN>`, then run `docker compose --profile cloudflared up -d`.
- **CrowdSec** — the `crowdsec` stack ships its CrowdSec engine, AppSec config
  and a web UI. Wiring its AppSec sidecar into GoDoxy needs a bouncer/AppSec
  key in the GoDoxy config (see `apps/crowdsec/README.md`); the core config
  ships without it.

## Security notes

- No live secrets are committed. `.env` and `apps/*/.env` are gitignored;
  `.env.example` files contain placeholders/defaults and blank secret values.
  Never commit a filled `.env` file.
- `scripts/leak-sweep.sh` + `.github/workflows/leak-sweep.yml` fail the build
  if a secret-shaped literal or a known private identifier appears in the
  worktree, paths, commit messages or git objects. The literal identifier list
  is a repository secret (optionally `LEAK_SWEEP_DENYLIST` /
  `LEAK_SWEEP_DENYLIST_FILE`), not part of this repo.
- All application routes are created from Docker labels and carry the `oidc`
  middleware, allowing only the `admin` Pocket ID group. Internal services use
  `proxy.exclude`. The only ungated app route is Pocket ID itself.
- GoDoxy, Dockhand, Dozzle and the Beszel agent mount the Docker socket or use
  host networking. They are part of your trust boundary; restrict `admin`
  group membership and host access accordingly.

## Agent layer

The repo layout is designed to be operated by an agent as well as a human. See
[docs/agents.md](docs/agents.md) for an overview of that setup — it is
documentation only and **not** part of the template.

## Licence

MIT — see [LICENSE](LICENSE). Third-party components keep their own licences;
see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
