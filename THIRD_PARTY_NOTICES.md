# Third-party notices and licences

This repository is MIT-licensed except for the third-party components listed
below, which remain under their own licences. Full licence texts are kept with
each component and/or in this file. No third-party licence is changed by the
repository's root MIT licence.

## MIT-licensed components

The following notices apply to the listed components. The MIT permission
notice below applies to each named component.

- **Viren070/docker-compose-template** — repository layout inspiration (and any
  README/config wording adapted from it) — Copyright (c) 2025 Viren070 —
  https://github.com/Viren070/docker-compose-template
- **EverShelf** — `apps/evershelf/mcp-server/` (vendored MCP server files) and
  the adapted `apps/evershelf/htaccess` — Copyright (c) 2026 Stimpfl Daniel —
  https://github.com/dadaloop82/EverShelf — full licence in `apps/evershelf/LICENSE`.
- **AIOManager** — `apps/streaming/patches/aiomanager/` (modified and verbatim
  upstream files) — Copyright (c) 2026 AIOManager Contributors —
  https://github.com/Sonicx161/AIOManager — full licence in
  `apps/streaming/patches/aiomanager/LICENSE`.
- **CrowdSec Hub whitelists parser** —
  `apps/crowdsec/config/parsers/s02-enrich/whitelists.yaml` (adapted from
  `crowdsecurity/whitelists`) — Copyright (c) 2025 CrowdSecurity —
  https://github.com/crowdsecurity/hub — notice in `apps/crowdsec/NOTICE.md`.
- **qrcode-generator** — `apps/nuvio2/app/assets/libs/qrcode-generator.js` —
  Copyright (c) 2009 Kazuhiko Arase —
  https://github.com/kazuhikoarase/qrcode-generator — full licence in
  `apps/nuvio2/app/assets/licenses/qrcode-generator.txt`.

MIT License text (applies to each component above):

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## GPL-3.0 components

These subtrees are **not** covered by the repository's MIT licence; their own
GPL-3.0 terms apply. Full licence texts are kept with the components.

- **NuvioWeb** — `apps/nuvio2/app/` — based on
  https://github.com/alphasquare404/NuvioWeb at commit
  `2ce199e8bbaf1720516a3a124f1e993c28add268`; GNU General Public License v3.0.
  Local changes: upstream `.github/`, `HANDOFF-CLAUDE-CODE.md` and
  `local.example.properties` were removed; `.env.example` was adapted; this
  notice's referenced licence/notice files were added. Source files are
  otherwise identical to that commit. Full licence:
  `apps/nuvio2/app/LICENSE`. Upstream credits are kept in
  `apps/nuvio2/app/README.md`.
- **Comet Prowlarr patch** — `apps/streaming/patches/comet/prowlarr.py` — a
  modified copy of code from https://github.com/g0ldyy/comet, GNU General
  Public License v3.0. Full licence: `apps/streaming/patches/comet/LICENSE`.
  Changes: local bounded Prowlarr grab fan-out patch.

## Apache-2.0 components

- **monicahq-mcp** — `apps/monicahq-mcp/src/` — based on
  https://github.com/jimternet/monicahq-mcp at commit
  `2823aeefc7712d87aeb9b959074679e0a990493f`; Apache License 2.0. Full licence:
  `apps/monicahq-mcp/src/LICENSE`. Changes: upstream tests, documentation and
  scripts were removed; `McpHttpBridgeController.java` was modified. No
  upstream NOTICE file accompanied the pinned tree. See
  `apps/monicahq-mcp/NOTICE.md`.

## Bundled component notices in `apps/nuvio2/app`

Keep these files with the source tree:

- `apps/nuvio2/app/LICENSE` — GPL-3.0 for NuvioWeb.
- `apps/nuvio2/app/docs/ffprobe-wasm-NOTICE.txt` and
  `apps/nuvio2/app/docs/ffprobe-wasm-COPYING.txt` — `@ffmpeg/core` 0.12.10,
  GPL-2.0-or-later.
- `apps/nuvio2/app/docs/browser-audio-wasm-NOTICE.txt`,
  `apps/nuvio2/app/docs/browser-audio-wasm-LGPL-2.1.txt` and
  `apps/nuvio2/app/docs/browser-audio-wasm-GPL-2.0.txt` — libav.js 6.10.9.0
  (LGPL-2.1) and `@wasm-audio-decoders/aac` / FAAD2 (GPL-2.0).
- `apps/nuvio2/app/vendor/browser-video-decoder/README.md`,
  `FFmpeg.LICENSE` (LGPL-2.1), `dav1d.LICENSE` (BSD-2-Clause), `decoder.c`
  (LGPL-2.1-or-later).
- `apps/nuvio2/app/assets/licenses/lucide.txt` — Lucide/Feather (ISC and MIT).
- `apps/nuvio2/app/assets/licenses/qrcode-generator.txt` — qrcode-generator,
  MIT, Copyright (c) 2009 Kazuhiko Arase.

## Runtime images (not redistributed)

Every `image:` reference in the Compose files is pulled at deploy time; no
third-party image is redistributed by this repository. Upstream image terms
still govern use (for example, `lemmary`'s upstream image is under PolyForm
Noncommercial 1.0.0 — this template's MIT licence does not relicense it).
