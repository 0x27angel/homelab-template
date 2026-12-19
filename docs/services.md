# Service catalogue

63 stacks ship in this template. Every app is opt-in through its Compose profile; `core` (GoDoxy + Pocket ID) is the only profile enabled by default.

| Service | Category | Summary | Profile | Status |
| --- | --- | --- | --- | --- |
| Act Runner | infrastructure | Forgejo Actions runner executing the docmom document gate and test suite on push | `act-runner` | active |
| Actualbudget | finance | Personal finance and budgeting application | `actualbudget` | active |
| Arr Stack | downloads | VPN-routed download, torrent, and indexer stack anchored by Gluetun | `arr` | active |
| Audiobookshelf | media | Audiobook and podcast library server | `audiobookshelf` | active |
| Bentopdf | utility | Browser-based PDF utility service | `bentopdf` | active |
| Beszel | monitoring | Lightweight system and container monitoring | `beszel` | active |
| Bg3Dash | games | Baldur’s Gate 3 companion dashboard | `bg3dash` | active |
| Bookorbit | books | Book tracking and reading management service | `bookorbit` | active |
| Books | books | Book and audiobook tracking/ingest stack | `books` | active |
| Cloudflared | ingress | Cloudflare Tunnel connector for homelab ingress. Routes *.example.com to the homelab Godoxy edge | `cloudflared` | active |
| CrowdSec | security | Intrusion detection and prevention system with web UI | `crowdsec` | active |
| DBHub | database | bytebase/dbhub | `dbhub` | active |
| Dockhand | admin | Docker management UI | `dockhand` | active |
| Dozzle | monitoring | Real-time Docker log viewer for homelab and VPS containers | `dozzle` | active |
| EverShelf | household | Pantry-of-record: stock, expiry, waste tracking, and internal shopping list with Mealie bridge | `evershelf` | experimental |
| example.com placeholder | portal | Public, no-auth placeholder page for the bare domain example.com | `apex` | active |
| F2dash | games | Fallout 2 | `f2dash` | active |
| Filebrowser | files | Web file manager for homelab storage | `filebrowser` | active |
| Firecrawl | tools | Self-hosted scraping, crawling, and markdown extraction API for agent web research | `firecrawl` | active |
| Git Forge (Forgejo) | dev | Self-hosted git forge (Forgejo) | `forgejo` | active |
| Glance | dashboard | Self-hosted content and system dashboard | `glance` | active |
| Godoxy (homelab ingress) | ingress | Homelab public ingress via Cloudflare + Cloudflared + Godoxy on :443. Replaces VPS as canonical edge. See compose.yaml | `core` | active (core) |
| Gokapi | utility | Self-hosted file sharing (Forceu/Gokapi) at file.example.com | `gokapi` | active |
| HA-MCP | mcp | homeassistant-ai/ha-mcp | `ha-mcp` | active |
| Habitica MCP | mcp | Habitica MCP server (stdio-only) for an agent profile - task and habit access over the Habitica API; the agent attaches per session via docker exec, with no network surface | `habitica-mcp` | active |
| Haven | chat | Self-hosted private chat (Discord alternative) at chat.example.com | `haven` | active |
| Hindsight | ai | Self-hosted long-term memory for Hermes agents (knowledge graph + multi-strategy recall + reflect synthesis) | `hindsight` | active |
| Immich | photos | Photo and video backup service with Postgres, Redis, and machine-learning sidecar | `immich` | active |
| Karakeep | knowledge | Bookmark manager with AI tagging | `karakeep` | active |
| Lab Tour | info | One-page plain-English tour of the homelab (hardware, OS, containers, network, agents, home automation, backups), served as a single static HTML file | `lab` | active |
| Learn | learning | Static host for self-hosted courses (Mermaid Diagrams, Super-Hermes) with OIDC auth | `learn` | active |
| Lemmary | documents | Document storage with OCR, AI metadata extraction and AI-assisted search. Serves a paperless-ngx-compatible API | `lemmary` | active |
| Llm | ai | Local LLM inference and chat services | `llm` | active |
| Mealie | household | Recipe and meal planning application | `mealie` | active |
| Medikeep | health | Medical records application | `medikeep` | active |
| Memos | productivity | Self-hosted memo and note timeline (usememos/memos) | `memos` | active |
| Monica (classic) | crm | Classic Monica CRM (monica:4.1.2) | `monicaclassic` | active |
| Monicahq MCP | crm | MCP server (jimternet/monicahq-mcp) giving agents read/write access to classic Monica CRM via HTTP /mcp on 127.0.0.1:8085. 177 tools | `monicahq-mcp` | active |
| notifyd | notifications | Policy gateway for the ntfy notification plane; dedupe, quiet hours, cap, digest | `notifyd` | active |
| Ntfy | notifications | Push notification service | `ntfy` | active |
| Nuvio Web trial (alphasquare) | media | Alphasquare NuvioWeb PWA client (browser + five same-origin bridges) as a trial instance beside nuvio.example.com; server-side media relays disabled | `nuvio2` | experimental |
| Open WebUI | ai | Personal multi-session chat front-end for the Assistant agent (Hermes OpenAI-compatible API) | `open-webui` | active |
| Papra | productivity | Minimalistic document archiving and management platform | `papra` | active |
| Pocket ID | identity | OIDC identity provider used by Godoxy and protected homelab applications | `core` | active (core) |
| Pricebuddy | shopping | Price tracking application and scraper | `pricebuddy` | active |
| PS5Upload | gaming | PS5Upload engine and web UI for a jailbroken PS5; also serves the MCP endpoint Hermes uses to drive the console | `ps5upload` | active |
| Radicale | productivity | CalDAV/CardDAV server holding Owner's calendars plus a shared calendar the agents read and write | `radicale` | active |
| RomM | media | Browser-play retro game library. EmulatorJS runs in the friend's browser; the server serves ROMs and metadata only | `romm` | active |
| Scrutiny | system | SMART disk health monitoring with historical trends and real-world failure thresholds | `scrutiny` | active |
| Searxng | search | Private metasearch service | `searxng` | active |
| Setup | media | One-click Nuvio provisioning for members: eight API calls behind Pocket ID, with a Setup receipt so a re-run updates the same accounts instead of duplicating them | `setup` | experimental |
| Sherlock | utility | Username search across 400+ social networks (Sherlock Project CLI) behind a thin stdlib-only web wrapper | `sherlock` | active |
| SilverBullet | productivity | SilverBullet read/write viewer for the Obsidian brain vault at /opt/docker/data/silverbullet/brain | `silverbullet` | active |
| SparkyFitness | health | Family fitness, food, water, and health logging application with MCP integration | `sparkyfitness` | active |
| Streaming | media | Streaming stack | `streaming` | active |
| TinySearch | ai | Local web-retrieval MCP server (SearXNG search → scrape → local ONNX rerank) shared by TinyWebUI and Hermes. Trialled to measure token efficiency against the default web_search/web_extract toolchain | `tinysearch` | experimental |
| TinyWebUI | ai | Lightweight chat front-end trialled side-by-side against Open WebUI, on the same Assistant agent backend. Kept only if it is measurably cheaper or faster to use | `tinywebui` | experimental |
| TURN Credentials | chat | Metered TURN credential broker for Haven voice | `turn-credentials` | parked |
| Umami | analytics | Privacy-friendly web analytics | `umami` | active |
| Vaultwarden | security | Self-hosted Bitwarden-compatible password manager containing high-value personal secrets | `vaultwarden` | active |
| Whispercpp | ai | Local speech-to-text service | `whispercpp` | active |
| Zerobyte | backup | Backup automation service for homelab data and restore workflows | `zerobyte` | active |
| Zigbee2MQTT | smart-home | Zigbee coordinator/bridge | `zigbee2mqtt` | active |
