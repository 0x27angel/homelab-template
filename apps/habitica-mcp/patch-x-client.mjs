// Add Habitica's required x-client header to the vendored server's axios client.
//
// Upstream (github.com/iBreaker/habitica-mcp-server@0.0.5) sets only x-api-user,
// x-api-key and Content-Type, so Habitica answers every request with
// HTTP 400 "Missing x-client headers" and never reaches auth.
//
// Runs at image build time and throws if the anchor is not exactly where we expect
// it, so a package bump cannot silently ship an unpatched image.
import { readFileSync, writeFileSync } from 'node:fs';

const FILE = '/app/node_modules/habitica-mcp-server/index.js';
const ANCHOR = "    'x-api-key': HABITICA_API_TOKEN,\n";
const HEADER = '    ' + "'x-client': `${HABITICA_USER_ID}-agent-habitica`,\n";

const src = readFileSync(FILE, 'utf8');
const hits = src.split(ANCHOR).length - 1;
if (hits !== 1) {
  throw new Error(`anchor found ${hits}x in ${FILE} (expected 1) — upstream changed, re-check this patch`);
}

const patched = src.replace(ANCHOR, ANCHOR + HEADER);
if (patched.split("'x-client'").length - 1 !== 1) {
  throw new Error('x-client header not present exactly once after patching');
}

writeFileSync(FILE, patched);
console.log('ok: x-client header patched into', FILE);
