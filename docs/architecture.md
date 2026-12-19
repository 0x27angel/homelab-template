# Architecture

## Request path

```mermaid
flowchart LR
    user([Browser]) -->|HTTPS| dns[Cloudflare DNS]
    dns -->|optional: Cloudflare Tunnel| cf[cloudflared container]
    cf -->|https://127.0.0.1:443| godoxy
    dns -->|wildcard A record| godoxy[GoDoxy :443]
    godoxy -->|Host route from Docker label| gate{Per-route middleware}
    gate -->|OIDC gate: admin group| app[App container]
    gate -->|Pocket ID login route only| pid[Pocket ID]
    app --> db[(App database / volume)]
    godoxy -.->|optional: CrowdSec AppSec| cs[CrowdSec]
```

## Authentication flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant G as GoDoxy
    participant P as Pocket ID
    B->>G: GET https://<alias>.<DOMAIN>
    G->>G: match route by Host label
    alt no valid session
        G-->>B: redirect to /auth/login
        B->>P: OIDC authorize (confidential client)
        P-->>B: passkey login
        P-->>G: /auth/callback?code=...
        G->>P: token exchange
        G->>G: check allowed_groups / allowed_users
        G-->>B: session cookie, redirect to original URL
    end
    G->>B: proxied response from the app
```
