'use strict';
/**
 * Metered TURN credential service.
 *
 * Owns the TURN credential lifecycle for Haven: creates credentials through
 * Metered's REST API, rotates them at half their lifetime (so a client always
 * holds at least half a TTL of validity and the up-to-2-minute propagation
 * delay is never on a call's critical path), serves the ICE server array to
 * WebRTC clients, and reports usage per credential.
 *
 * The account secret key never leaves this process: clients get the
 * credential-scoped values that a TURN client legitimately needs, nothing else.
 */
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

const APP = String(process.env.METERED_APP || '').trim();
const SECRET = String(process.env.METERED_SECRET_KEY || '').trim();
const TTL = Number.parseInt(process.env.CREDENTIAL_TTL_SECONDS || '86400', 10);
const ROTATE_AT = Number.parseInt(
  process.env.ROTATE_AT_SECONDS || String(Math.floor(TTL / 2)), 10);
const LABEL = String(process.env.CREDENTIAL_LABEL || 'haven').trim();
const PORT = Number.parseInt(process.env.PORT || '8080', 10);
const STATE_FILE = process.env.STATE_FILE || '/data/state.json';
const ADMIN_TOKEN = String(process.env.ADMIN_TOKEN || '').trim();

const ICE_CACHE_MS = 5 * 60 * 1000;
const USAGE_CACHE_MS = 60 * 1000;
const TICK_MS = 60 * 1000;

if (!APP || !SECRET) {
  console.error('turn-credentials: METERED_APP and METERED_SECRET_KEY are required');
  process.exit(1);
}
if (!Number.isInteger(TTL) || TTL < 300) {
  console.error('turn-credentials: CREDENTIAL_TTL_SECONDS must be an integer >= 300');
  process.exit(1);
}

const BASE = `https://${APP}.metered.live/api/v1/turn`;

/* Never let a key reach a log line: strip query values from anything printed. */
const redact = (s) => String(s).replace(/(secretKey|apiKey)=[^&\s"']+/gi, '$1=***');

async function call(pathname, { method = 'GET', auth = 'secret', query = {}, body } = {}) {
  const url = new URL(BASE + pathname);
  for (const [k, v] of Object.entries(query)) url.searchParams.set(k, String(v));
  if (auth === 'secret') url.searchParams.set('secretKey', SECRET);
  const res = await fetch(url, {
    method,
    headers: body ? { 'content-type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(15000),
  });
  const text = await res.text();
  let data;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    const err = new Error(`${method} ${pathname} -> ${res.status}: ${redact(JSON.stringify(data))}`);
    err.status = res.status;
    throw err;
  }
  return data;
}

/* ---------------------------------------------------------------- state --- */

let state = { current: null, previous: null, ice: null, iceFetchedAt: 0, usage: null, usageFetchedAt: 0 };

function loadState() {
  try {
    const parsed = JSON.parse(fs.readFileSync(STATE_FILE, 'utf8'));
    if (parsed && parsed.current) {
      state.current = parsed.current;
      state.previous = parsed.previous || null;
      console.log('[turn] loaded state: current expires',
        new Date(state.current.expiresAt).toISOString());
    }
  } catch (err) {
    if (err.code !== 'ENOENT') console.warn('[turn] state load failed:', redact(err.message));
  }
}

function saveState() {
  fs.mkdirSync(path.dirname(STATE_FILE), { recursive: true });
  const tmp = `${STATE_FILE}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify({ current: state.current, previous: state.previous }, null, 2),
    { mode: 0o600 });
  fs.renameSync(tmp, STATE_FILE);
}

/* ----------------------------------------------------------- lifecycle --- */

async function createCredential() {
  const created = await call('/credential', {
    method: 'POST',
    body: { expiryInSeconds: TTL, label: LABEL },
  });
  const now = Date.now();
  if (!created || !created.username) throw new Error('Metered returned no username');
  return {
    username: created.username,
    password: created.password,
    apiKey: created.apiKey,
    label: created.label || LABEL,
    createdAt: now,
    expiresAt: now + (Number(created.expiryInSeconds) || TTL) * 1000,
  };
}

async function rotate(reason) {
  const fresh = await createCredential();
  /* The old credential is kept, not deleted: a client that has not refreshed
   * yet still holds it, and per Metered's rotation guide it must stay valid
   * until it expires on its own. */
  if (state.current) state.previous = state.current;
  state.current = fresh;
  state.ice = null;
  state.iceFetchedAt = 0;
  state.usage = null;
  state.usageFetchedAt = 0;
  saveState();
  console.log(`[turn] rotated (${reason}) label=${fresh.label} expires=${new Date(fresh.expiresAt).toISOString()}`);
  return fresh;
}

async function ensureFresh() {
  const now = Date.now();
  if (state.previous && state.previous.expiresAt <= now) {
    state.previous = null;
    saveState();
  }
  if (!state.current) return rotate('bootstrap');
  if (state.current.expiresAt <= now) return rotate('expired');
  if (now - state.current.createdAt >= ROTATE_AT * 1000) return rotate('half-life');
  return null;
}

/* ---------------------------------------------------------------- reads --- */

async function getIce() {
  if (state.ice && Date.now() - state.iceFetchedAt < ICE_CACHE_MS) return state.ice;
  if (!state.current) throw new Error('no credential yet');
  const arr = await call('/credentials', { auth: 'none', query: { apiKey: state.current.apiKey } });
  const list = Array.isArray(arr) ? arr : (arr && arr.iceServers) || [];
  if (!list.length) throw new Error('Metered returned an empty ICE server list');
  state.ice = list;
  state.iceFetchedAt = Date.now();
  return list;
}

async function getUsage(force = false) {
  if (!force && state.usage && Date.now() - state.usageFetchedAt < USAGE_CACHE_MS) return state.usage;
  const account = await call('/current_usage');
  const credentials = [];
  for (const c of [state.current, state.previous].filter(Boolean)) {
    let usageInGB = null;
    let error = null;
    try {
      const u = await call('/current_usage_for_user', { query: { username: c.username } });
      usageInGB = u && typeof u.usageInGB === 'number' ? u.usageInGB : null;
    } catch (err) {
      /* A not-yet-propagated credential has no usage row yet; that is normal. */
      if (err.status !== 401) error = redact(err.message);
    }
    credentials.push({
      label: c.label,
      username: c.username,
      createdAt: new Date(c.createdAt).toISOString(),
      expiresAt: new Date(c.expiresAt).toISOString(),
      usageInGB,
      ...(error ? { error } : {}),
    });
  }
  state.usage = {
    account: {
      quotaInGB: account?.quotaInGB ?? null,
      usageInGB: account?.usageInGB ?? null,
      overageInGB: account?.overageInGB ?? null,
    },
    credentials,
    checkedAt: new Date().toISOString(),
  };
  state.usageFetchedAt = Date.now();
  return state.usage;
}

/* --------------------------------------------------------------- routes --- */

function json(res, status, payload) {
  const body = JSON.stringify(payload, null, 2);
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store',
    'content-length': Buffer.byteLength(body),
  });
  res.end(body);
}

function privateAddress(req) {
  const a = String(req.socket.remoteAddress || '');
  return a === '::1' || a === '127.0.0.1' || a.startsWith('::ffff:127.') ||
    a.startsWith('::ffff:172.') || a.startsWith('172.') || a.startsWith('10.') ||
    a.startsWith('192.168.') || a.startsWith('::ffff:10.') || a.startsWith('::ffff:192.168.');
}

function summary(c) {
  if (!c) return null;
  return {
    label: c.label,
    createdAt: new Date(c.createdAt).toISOString(),
    expiresAt: new Date(c.expiresAt).toISOString(),
    secondsRemaining: Math.max(0, Math.round((c.expiresAt - Date.now()) / 1000)),
  };
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost');
  try {
    if (req.method === 'GET' && url.pathname === '/health') {
      return json(res, 200, {
        ok: !!state.current,
        app: APP,
        current: summary(state.current),
        previous: summary(state.previous),
        rotation: { ttlSeconds: TTL, rotateAfterSeconds: ROTATE_AT },
      });
    }

    if (req.method === 'GET' && url.pathname === '/ice-servers') {
      const iceServers = await getIce();
      return json(res, 200, { iceServers, expiresAt: state.current?.expiresAt ?? null });
    }

    if (req.method === 'GET' && url.pathname === '/usage') {
      const usage = await getUsage(url.searchParams.get('fresh') === '1');
      return json(res, 200, usage);
    }

    if (req.method === 'POST' && url.pathname === '/rotate') {
      const allowed = ADMIN_TOKEN
        ? req.headers['x-admin-token'] === ADMIN_TOKEN
        : privateAddress(req);
      if (!allowed) return json(res, 403, { error: 'forbidden' });
      const fresh = await rotate('manual');
      return json(res, 200, { ok: true, current: summary(fresh), previous: summary(state.previous) });
    }

    return json(res, 404, { error: 'not found' });
  } catch (err) {
    console.error('[turn] request failed:', redact(err.message));
    return json(res, 502, { error: redact(err.message) });
  }
});

/* ----------------------------------------------------------------- boot --- */

loadState();
ensureFresh()
  .catch((err) => console.error('[turn] initial credential failed:', redact(err.message)))
  .finally(() => {
    server.listen(PORT, '0.0.0.0', () => {
      console.log(`[turn] listening on :${PORT} app=${APP} ttl=${TTL}s rotateAt=${ROTATE_AT}s label=${LABEL}`);
    });
  });

setInterval(() => {
  ensureFresh().catch((err) => console.error('[turn] rotate check failed:', redact(err.message)));
}, TICK_MS).unref();

for (const sig of ['SIGTERM', 'SIGINT']) {
  process.on(sig, () => server.close(() => process.exit(0)));
}
