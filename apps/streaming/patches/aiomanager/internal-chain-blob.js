// Spec 030 R2 — build the client-state entry for a managed account.
//
// The shapes below are copied from the owner's 2026-11-01 export (14-field account,
// 6-field connection, 8-field installed addon, 14-field failover rule). They are pinned in
// sync-blob-fixture.json; if AIOManager changes them the fixture test fails before we write
// a row its UI cannot render.
import crypto from 'node:crypto'
import { mergeAccount, hasDuplicateIdentity, readEnvelope, writeEnvelope, toKey } from './sync-blob.js'

/** sha256 of the stored plaintext; the app hashes pre-stamp, so a mismatch only costs a 200. */
function hashOf(text) {
  return crypto.createHash('sha256').update(text).digest('hex')
}

/**
 * The server's own record of the session is authoritative. A blob connection whose id is not
 * server_credentials.connection_id cannot be refreshed, so the dashboard reports an expired
 * session even though the token is valid: every healthy account matches on this id.
 */
export async function resolveConnectionId(db, payload) {
  if (payload.connection_id) return payload.connection_id
  try {
    const row = await db.get(
      'SELECT connection_id FROM server_credentials WHERE account_id = $1 AND sync_user = $2 LIMIT 1',
      [payload.account_id, payload.sync_user])
    if (row && row.connection_id) return row.connection_id
  } catch (err) { /* a fresh id beats no row at all */ }
  return crypto.randomUUID()
}

/** The account object the dashboard renders. */
export function buildAccount(payload, now) {
  const id = payload.account_id
  if (!id) throw new Error('account_id is required')
  // Measured on a healthy account: the account row carries NO authKey; the token lives only in
  // the connection's credentials. MS epoch, not seconds — a seconds value reads as 1970 and the
  // row is reported as an expired session.
  const key = payload.nuvio_auth_key || ''
  const expiresAt = payload.expires_at == null ? null
    : (Number(payload.expires_at) < 1e12 ? Number(payload.expires_at) * 1000 : Number(payload.expires_at))
  const connection = key || payload.refresh_token ? {
    // The server's own record of the session is authoritative: server_credentials.connection_id.
    // A blob connection with any other id cannot be refreshed, and the row is reported as an
    // expired session even though the token is fine.
    id: payload.connection_id || crypto.randomUUID(),
    platform: 'nuvio',
    connectionType: 'native',
    enabled: true,
    credentials: {
      accessToken: key,
      refreshToken: payload.refresh_token,
      expiresAt,
      profileId: payload.profile_id || null,
      profileIndex: String(payload.profile_index ?? 1),
      email: payload.email || '',
    },
    capabilities: ['watch-history', 'library', 'addons'],
  } : null

  return {
    id,
    name: payload.name || 'member',
    authKey: '',
    accentColor: payload.accent_color || '#5b8def',
    emoji: payload.emoji || '',
    profiles: [],
    deletedAddons: [],
    addons: (payload.addons || []).map((a) => ({
      transportUrl: a.transportUrl || a.url,
      manifestId: a.manifestId
        || (a.manifest?.id ? `${a.manifest.id}:${a.manifest.version || '0.0.0'}` : ''),
      manifest: a.manifest || null,
      flags: a.flags || { enabled: true },
      metadata: a.metadata || {},
    })),
    connections: connection ? [connection] : [],
    primaryConnectionId: connection ? connection.id : '',
    apiKey: payload.api_key || '',
    hideLastWatched: false,
    hideAddonPreview: false,
    hidePlatformLogos: false,
    // our own identity markers; the UI ignores unknown fields and the merge reads them back
    sub: payload.sub || null,
    profileIndex: Number(payload.profile_index ?? 1),
  }
}

/** The two failover rules, one per chain, in the exported shape. */
export function buildRules(payload, now) {
  const stamp = new Date(now).toISOString()
  return (payload.chains || []).map((chain, i) => ({
    id: `${payload.account_id}:chain-${i + 1}`,
    accountId: payload.account_id,
    priorityChain: chain.urls,
    isActive: true,
    status: 'monitoring',
    activeUrl: chain.urls[0],
    isAutomatic: true,
    stabilization: {},
    webhookUrl: '',
    notifyEnabled: true,
    customCheckUrls: [],
    platform: 'nuvio',
    connectionId: payload.connection_id || '',
    lastCheck: stamp,
  }))
}

/** The addon library entry for a url, created once and reused by every account. */
function ensureSavedAddon(state, addon) {
  const lib = Array.isArray(state.addons?.savedAddons) ? state.addons.savedAddons : []
  const url = addon.transportUrl || addon.url
  const found = lib.find((s) => s && (s.installUrl === url))
  if (found) return found.id
  const stamp = new Date().toISOString()
  const entry = {
    id: crypto.randomUUID().replace(/-/g, '').slice(0, 8),
    name: addon.metadata?.customName || addon.manifest?.name || addon.manifestId || 'addon',
    installUrl: url,
    sourceType: 'url',
    manifest: addon.manifest || {},
    createdAt: stamp,
    updatedAt: stamp,
    lastUsed: stamp,
    tags: /backup/i.test(addon.metadata?.customName || '') ? ['backup'] : [],
    profileId: null,
    sortOrder: lib.length,
    metadata: {},
    autoRestore: true,
    syncWithInstalled: true,
  }
  state.addons = { ...(state.addons || { version: '1.0', savedAddons: [] }) }
  state.addons.savedAddons = [...lib, entry]
  return entry.id
}

/** `{installedAddons}` exactly as the export carries it. */
export function buildAccountState(payload, now, state) {
  const stamp = new Date(now).toISOString()
  return {
    accountId: payload.account_id,
    installedAddons: (payload.addons || []).map((a) => {
      const custom = a.metadata?.customName || ''
      const backup = /backup/i.test(custom)
      return {
        // the dashboard joins this to addons.savedAddons; a synthesised id renders v0.0.0
        savedAddonId: state ? ensureSavedAddon(state, a) : (a.manifestId || ''),
        addonId: a.manifest?.id || a.manifestId || '',
        installUrl: a.transportUrl || a.url,
        installedAt: stamp,
        installedVia: 'sync',
        appliedTags: [],
        flags: { enabled: (a.flags?.enabled ?? true) && !backup, official: false },
        syncToLibrary: true,
      }
    }),
    lastSync: stamp,
  }
}

/**
 * Merge one managed account into a client state.
 * Returns { state, duplicate } — `duplicate` is true when another row already owns the identity,
 * in which case the state is returned untouched.
 */
export function applyAccount(state, payload, now = Date.now()) {
  const account = buildAccount(payload, now)
  if (hasDuplicateIdentity(state, account, payload.profile_index)) {
    return { state, duplicate: true }
  }
  // the library entry is created inside buildAccountState, so it must see the live state
  const working = structuredClone(state)
  const accountState = buildAccountState(payload, now, working)
  const next = mergeAccount(working, {
    account,
    apiKey: payload.api_key || '',
    accountState,
    rules: buildRules(payload, now),
  })
  return { state: next, duplicate: false }
}

/**
 * Merge one account into the tenant's cloud state, in the store.
 *
 * `decryptAtRest`/`encryptAtRest` are the app's own at-rest functions (crypto.js + keys.js), passed
 * in so this stays testable without the encryption key. Order matters: archive the row first, so a
 * failure half way leaves the previous state recoverable from kv_store_history.
 */
// Ids an operator deliberately removed. The dashboard's browser copy is the only other writer to
// the tenant row (ADR 030), and it holds whatever it last rendered — so without this list a stale
// tab silently resurrects deleted test accounts on its next push. Stored in kv_store, not in code.
async function loadTombstones(db) {
  try {
    const row = await db.get("SELECT value FROM kv_store WHERE key = 'tombstones:purged_accounts'", [])
    if (!row || !row.value) return new Set()
    const ids = JSON.parse(row.value)
    return new Set(Array.isArray(ids) ? ids.map(String) : [])
  } catch {
    return new Set()
  }
}

export function stripTombstoned(state, tombstones) {
  if (!tombstones || !tombstones.size) return { state, dropped: [] }
  const dropped = state.accounts.filter((a) => tombstones.has(String(a.id))).map((a) => String(a.id))
  if (!dropped.length) return { state, dropped: [] }
  return {
    state: {
      ...state,
      accounts: state.accounts.filter((a) => !tombstones.has(String(a.id))),
      failover: {
        ...(state.failover || {}),
        rules: (state.failover?.rules || []).filter(
          (r) => !tombstones.has(String(r.accountId || r.account_id)),
        ),
      },
      accountStates: Object.fromEntries(
        Object.entries(state.accountStates || {}).filter(([id]) => !tombstones.has(String(id))),
      ),
      apiKeys: Object.fromEntries(
        Object.entries(state.apiKeys || {}).filter(([id]) => !tombstones.has(String(id))),
      ),
    },
    dropped,
  }
}

export async function writeCloudState({ db, decryptAtRest, encryptAtRest, tenantKey, syncUser, payload, now = Date.now() }) {
  if (!tenantKey) return { skipped: 'no tenant key' }
  const row = await db.get('SELECT value, content_hash, updated_at FROM kv_store WHERE key = $1', [syncUser])
  if (!row) return { skipped: 'no cloud state' }

  const envelope = JSON.parse(decryptAtRest(row.value))
  let state
  try {
    state = readEnvelope(envelope, toKey(tenantKey))
  } catch (err) {
    // The dashboard can store the row as raw client ciphertext (zero-knowledge). The server has no
    // key for that shape, so the merge is impossible — report it instead of failing the member.
    return { written: false, skipped: `client state is not server-readable (${err.message})` }
  }

  if (!payload.connection_id) {
    payload = { ...payload, connection_id: await resolveConnectionId(db, payload) }
  }
  const { state: applied, duplicate } = applyAccount(state, payload, now)
  if (duplicate) return { skipped: 'duplicate account' }

  const tombstones = await loadTombstones(db)
  if (payload.account_id && tombstones.has(String(payload.account_id))) {
    return { written: false, skipped: 'tombstoned' }
  }
  const { state: merged, dropped } = stripTombstoned(applied, tombstones)

  const next = {
    ...envelope,
    ...writeEnvelope(merged, toKey(tenantKey), {
        compressed: envelope.compressed !== false,
        // Preserve the client's own choice: a zero-knowledge row stays unencrypted for us.
        encrypted: envelope.isEncrypted === true,
    }),
    syncedAt: new Date(now).toISOString(),
    // keep the plaintext mirrors the server exposes to the UI in step with the payload
    apiKeys: merged.apiKeys,
    canonicalAddons: merged.canonicalAddons ?? envelope.canonicalAddons,
  }
  if (next.data === envelope.data) return { skipped: 'unchanged' }

  const stored = JSON.stringify(next)
  await db.run(
    `INSERT INTO kv_store_history (key, value, password, updated_at, content_hash, archived_at)
     SELECT key, value, password, updated_at, content_hash, $1 FROM kv_store WHERE key = $2`,
    [now, syncUser])
  await db.run('UPDATE kv_store SET value = $1, content_hash = $2, updated_at = $3 WHERE key = $4',
    [encryptAtRest(stored), hashOf(stored), now, syncUser])
  return { written: true, accounts: merged.accounts.length, dropped: dropped.length ? dropped : undefined }
}

/**
 * Read the tenant's account list back out of the blob (spec 032 T4).
 *
 * The write path is worthless if nothing checks that it landed, and the only honest check is the
 * same decrypt the dashboard performs on load. Used by the `verify-visible` action so a run can
 * score "visible in AIOManager" from the row itself rather than from the fact that a POST returned.
 */
export async function readCloudState({ db, decryptAtRest, tenantKey, syncUser }) {
  if (!tenantKey) return { skipped: 'no tenant key' }
  const row = await db.get('SELECT value FROM kv_store WHERE key = $1', [syncUser])
  if (!row) return { skipped: 'no cloud state' }
  let envelope
  try {
    envelope = JSON.parse(decryptAtRest(row.value))
  } catch (err) {
    return { skipped: `cloud state is unreadable at rest (${err.message})` }
  }
  try {
    const state = readEnvelope(envelope, toKey(tenantKey))
    return { accounts: state.accounts || [] }
  } catch (err) {
    // A zero-knowledge row is legal: the dashboard re-encrypted it with a key we do not hold.
    return { skipped: `client state is not server-readable (${err.message})` }
  }
}
