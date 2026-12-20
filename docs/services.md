# Service catalogue

58 stacks ship in this template. Every app is opt-in through its Compose profile; `core` (GoDoxy + Pocket ID) is the only profile enabled by default.

## Core

| Service | Summary | Profile | Status |
| --- | --- | --- | --- |
| Godoxy (homelab ingress) | Homelab public ingress via Cloudflare + Cloudflared + Godoxy on :443. Replaces VPS as canonical edge. See compose.yaml | `core` | active (core) |
| Pocket ID | OIDC identity provider used by Godoxy and protected homelab applications | `core` | active (core) |

## Infrastructure

| Service | Summary | Profile | Status |
| --- | --- | --- | --- |
| Act Runner | Forgejo Actions runner executing the docmom document gate and test suite on push | `act-runner` | active |
| Beszel | Lightweight system and container monitoring | `beszel` | active |
| Cloudflared | Cloudflare Tunnel connector for homelab ingress. Routes *.example.com to the homelab Godoxy edge | `cloudflared` | active |
| CrowdSec | Intrusion detection and prevention system with web UI | `crowdsec` | active |
| DBHub | bytebase/dbhub | `dbhub` | active |
| Dockhand | Docker management UI | `dockhand` | active |
| Dozzle | Real-time Docker log viewer for homelab and VPS containers | `dozzle` | active |
| Filebrowser | Web file manager for homelab storage | `filebrowser` | active |
| Git Forge (Forgejo) | Self-hosted git forge (Forgejo) | `forgejo` | active |
| Glance | Self-hosted content and system dashboard | `glance` | active |
| Gokapi | Self-hosted file sharing (Forceu/Gokapi) at file.example.com | `gokapi` | active |
| notifyd | Policy gateway for the ntfy notification plane; dedupe, quiet hours, cap, digest | `notifyd` | active |
| Ntfy | Push notification service | `ntfy` | active |
| Scrutiny | SMART disk health monitoring with historical trends and real-world failure thresholds | `scrutiny` | active |
| Vaultwarden | Self-hosted Bitwarden-compatible password manager containing high-value personal secrets | `vaultwarden` | active |
| Zerobyte | Backup automation service for homelab data and restore workflows | `zerobyte` | active |

## Media, gaming & communication

| Service | Summary | Profile | Status |
| --- | --- | --- | --- |
| Arr Stack | VPN-routed download, torrent, and indexer stack anchored by Gluetun | `arr` | active |
| Audiobookshelf | Audiobook and podcast library server | `audiobookshelf` | active |
| Bookorbit | Book tracking and reading management service | `bookorbit` | active |
| Shelfmark | Book and audiobook tracking/ingest stack | `books` | active |
| Haven | Self-hosted private chat (Discord alternative) at chat.example.com | `haven` | active |
| Immich | Photo and video backup service with Postgres, Redis, and machine-learning sidecar | `immich` | active |
| Nuvio Web trial (alphasquare) | Alphasquare NuvioWeb PWA client (browser + five same-origin bridges) as a trial instance beside nuvio.example.com; server-side media relays disabled | `nuvio2` | experimental |
| PS5Upload | PS5Upload engine and web UI for a jailbroken PS5; also serves the MCP endpoint Hermes uses to drive the console | `ps5upload` | active |
| RomM | Browser-play retro game library. EmulatorJS runs in the browser; the server serves ROMs and metadata only | `romm` | active |
| Streaming | Streaming stack | `streaming` | active |
| TURN Credentials | Metered TURN credential broker for Haven voice | `turn-credentials` | parked |

## AI & agent tools

| Service | Summary | Profile | Status |
| --- | --- | --- | --- |
| Firecrawl | Self-hosted scraping, crawling, and markdown extraction API for agent web research | `firecrawl` | active |
| HA-MCP | homeassistant-ai/ha-mcp | `ha-mcp` | active |
| Habitica MCP | Habitica MCP server (stdio-only) for an agent profile - task and habit access over the Habitica API; the agent attaches per session via docker exec, with no network surface | `habitica-mcp` | active |
| Hindsight | Self-hosted long-term memory for Hermes agents (knowledge graph + multi-strategy recall + reflect synthesis) | `hindsight` | active |
| ik_llama.cpp | Local LLM inference and chat services | `llm` | active |
| Monicahq MCP | MCP server (jimternet/monicahq-mcp) giving agents read/write access to classic Monica CRM via HTTP /mcp on 127.0.0.1:8085. 177 tools | `monicahq-mcp` | active |
| Open WebUI | Personal multi-session chat front-end for the Assistant agent (Hermes OpenAI-compatible API) | `open-webui` | active |
| Searxng | Private metasearch service | `searxng` | active |
| TinySearch | Local web-retrieval MCP server (SearXNG search → scrape → local ONNX rerank) shared by TinyWebUI and Hermes. Trialled to measure token efficiency against the default web_search/web_extract toolchain | `tinysearch` | experimental |
| TinyWebUI | Lightweight chat front-end trialled side-by-side against Open WebUI, on the same Assistant agent backend. Kept only if it is measurably cheaper or faster to use | `tinywebui` | experimental |
| Whispercpp | Local speech-to-text service | `whispercpp` | active |

## Productivity & knowledge

| Service | Summary | Profile | Status |
| --- | --- | --- | --- |
| Actualbudget | Personal finance and budgeting application | `actualbudget` | active |
| Bentopdf | Browser-based PDF utility service | `bentopdf` | active |
| Karakeep | Bookmark manager with AI tagging | `karakeep` | active |
| Learn | Static host for self-hosted courses (Mermaid Diagrams, Super-Hermes) with OIDC auth | `learn` | active |
| Lemmary | Document storage with OCR, AI metadata extraction and AI-assisted search. Serves a paperless-ngx-compatible API | `lemmary` | active |
| Memos | Self-hosted memo and note timeline (usememos/memos) | `memos` | active |
| Papra | Minimalistic document archiving and management platform | `papra` | active |
| Radicale | CalDAV/CardDAV server holding personal calendars plus a shared calendar the agents read and write | `radicale` | active |
| SilverBullet | SilverBullet read/write viewer for the Obsidian brain vault at /opt/docker/data/silverbullet/brain | `silverbullet` | active |

## Home & personal

| Service | Summary | Profile | Status |
| --- | --- | --- | --- |
| EverShelf | Pantry-of-record: stock, expiry, waste tracking, and internal shopping list with Mealie bridge | `evershelf` | experimental |
| Mealie | Recipe and meal planning application | `mealie` | active |
| Medikeep | Medical records application | `medikeep` | active |
| Monica (classic) | Classic Monica CRM (monica:4.1.2) | `monicaclassic` | active |
| SparkyFitness | Family fitness, food, water, and health logging application with MCP integration | `sparkyfitness` | active |
| Zigbee2MQTT | Zigbee coordinator/bridge | `zigbee2mqtt` | active |

## Utilities & shopping

| Service | Summary | Profile | Status |
| --- | --- | --- | --- |
| Pricebuddy | Price tracking application and scraper | `pricebuddy` | active |
| Sherlock | Username search across 400+ social networks (Sherlock Project CLI) behind a thin stdlib-only web wrapper | `sherlock` | active |
| Umami | Privacy-friendly web analytics | `umami` | active |
