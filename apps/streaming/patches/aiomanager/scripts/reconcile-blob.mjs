// Visibility reconciliation (spec 032 T5, ADR 030).
//
// One writer puts members into AIOManager's tenant blob; a browser push holding a stale copy can
// still add or remove one (last write wins). Nothing in our code does either, so the defence is to
// notice both directions:
//
//   missing — the server knows the account, the dashboard would not render it
//   extras  — the dashboard renders an account no credential row backs (always debris)
//
// Runs INSIDE the aiomanager container (only place with better-sqlite3 and the app's crypto):
//
//   docker exec aiomanager /nodejs/bin/node /app/server/scripts/reconcile-blob.mjs --check
//   docker exec aiomanager /nodejs/bin/node /app/server/scripts/reconcile-blob.mjs --apply   # re-assert missing
//   docker exec aiomanager /nodejs/bin/node /app/server/scripts/reconcile-blob.mjs --prune   # drop extras, tombstone them
//
// Exit codes: 0 clean (or repaired) · 1 a repair failed · 2 cannot check.
import crypto from 'node:crypto'
import db from '/app/server/db.js'
import { decrypt, encrypt } from '/app/server/crypto.js'
import { FALLBACK_KEYS } from '/app/server/keys.js'
import { readCloudState, writeCloudState, stripTombstoned } from '/app/server/routes/internal-chain-blob.js'
import { readEnvelope, writeEnvelope, toKey } from '/app/server/routes/sync-blob.js'

const APPLY = process.argv.includes('--apply')
const PRUNE = process.argv.includes('--prune')
const TOMBSTONE_KEY = 'tombstones:purged_accounts'
const out = (obj) => console.log(JSON.stringify(obj))

try {
  await db.init()

  // The tenant is the one kv_store row that carries a blob, not a per-user local cache.
  // Not by size: a zero-knowledge row is small and opaque, and that is exactly when this script has
  // to run. The tenant is a UUID-shaped key, most recently updated first.
  const row = (await db.query(
    "SELECT key FROM kv_store WHERE key GLOB '????????-????-????-????-????????????' AND length(value) > 500 ORDER BY updated_at DESC LIMIT 1"))[0]
  if (!row) { out({ ok: false, reason: 'no tenant blob in kv_store' }); process.exit(2) }
  const tenant = row.key
  const key = toKey(process.env.AIOM_SYNC_KEY || '')

  const read = () => readCloudState({
    db,
    decryptAtRest: (v) => decrypt(v, FALLBACK_KEYS),
    tenantKey: process.env.AIOM_SYNC_KEY || '',
    syncUser: tenant,
  })

  let state = await read()
  let restored = null
  if (state.skipped) {
    // Zero-knowledge tenant: a browser re-created the cloud row with a key derived from the member's
    // master password, which the server never sees. ADR 030 needs a readable row — the writer, the
    // read-back and this reconciliation all depend on it — so put back the newest snapshot that
    // still decrypts, and say so. Without this the family dashboard silently leaves server control.
    const rows = await db.query(
      'SELECT rowid, value FROM kv_store_history WHERE key = $1 ORDER BY archived_at DESC LIMIT 20', [tenant])
    for (const row of rows) {
      try {
        const envelope = JSON.parse(decrypt(row.value, FALLBACK_KEYS))
        const candidate = readEnvelope(envelope, key)
        if (!candidate.accounts || !candidate.accounts.length) continue
        const now = Date.now()
        await db.run(
          `INSERT INTO kv_store_history (key, value, password, updated_at, content_hash, archived_at)
           SELECT key, value, password, updated_at, content_hash, $1 FROM kv_store WHERE key = $2`, [now, tenant])
        await db.run('UPDATE kv_store SET value = $1, updated_at = $2 WHERE key = $3', [row.value, now, tenant])
        restored = { fromRow: row.rowid, accounts: candidate.accounts.length }
        break
      } catch {
        // not server-readable either; keep walking back
      }
    }
    if (!restored) { out({ ok: false, reason: state.skipped, tenant, restored: null }); process.exit(2) }
    state = await read()
    if (state.skipped) { out({ ok: false, reason: state.skipped, tenant, restored }); process.exit(2) }
  }

  const visible = new Set(state.accounts.map((a) => String(a.id)))

  // Server-side truth: an account with a nuvio credential is a member who must be visible.
  const expected = await db.query(
    "SELECT DISTINCT account_id FROM server_credentials WHERE credential_type = 'nuvio' AND account_id IS NOT NULL")
  const expectedIds = expected.map((r) => String(r.account_id))
  const missing = expectedIds.filter((id) => !visible.has(id))
  // The inverse: an account the dashboard renders with no credential row behind it is debris — the
  // single writer only writes what registration created.
  const extras = state.accounts
    .filter((a) => !expectedIds.includes(String(a.id)))
    .map((a) => ({ id: String(a.id), name: a.name || null }))

  const base = { tenant, visible: visible.size, expected: expectedIds.length, missing, extras }

  // --prune: remove extras and tombstone them, because the browser that rendered them will push
  // the old list back (see loadTombstones in internal-chain-blob.js).
  if (PRUNE && extras.length) {
    const dropIds = new Set(extras.map((e) => e.id))
    const pruned = stripTombstoned(state, dropIds).state
    const cur = (await db.query('SELECT value FROM kv_store WHERE key = $1', [tenant]))[0]
    const envelope = JSON.parse(decrypt(cur.value, FALLBACK_KEYS))
    const next = {
      ...envelope,
      ...writeEnvelope(pruned, key, {
        compressed: envelope.compressed !== false,
        encrypted: envelope.isEncrypted === true,
      }),
      syncedAt: new Date().toISOString(),
      apiKeys: pruned.apiKeys,
      canonicalAddons: pruned.canonicalAddons ?? envelope.canonicalAddons,
    }
    const stored = JSON.stringify(next)
    const now = Date.now()
    await db.run(
      `INSERT INTO kv_store_history (key, value, password, updated_at, content_hash, archived_at)
       SELECT key, value, password, updated_at, content_hash, $1 FROM kv_store WHERE key = $2`, [now, tenant])
    await db.run('UPDATE kv_store SET value = $1, content_hash = $2, updated_at = $3 WHERE key = $4',
      [encrypt(stored, FALLBACK_KEYS), crypto.createHash('sha256').update(stored).digest('hex'), now, tenant])

    const tb = (await db.query('SELECT value FROM kv_store WHERE key = $1', [TOMBSTONE_KEY]))[0]
    const known = new Set(tb ? JSON.parse(tb.value) : [])
    for (const id of dropIds) known.add(id)
    const ids = [...known]
    // No ON CONFLICT here: this app's db wrapper rejects a statement that reuses $2 (the UPDATE
    // clause), which fails with "Too few parameter values". Delete-then-insert avoids the shape.
    await db.run('DELETE FROM kv_store WHERE key = $1', [TOMBSTONE_KEY])
    await db.run('INSERT INTO kv_store (key, value, updated_at) VALUES ($1, $2, $3)',
      [TOMBSTONE_KEY, JSON.stringify(ids), now])
    out({ ok: true, pruned: extras, tombstoned: ids.length, restored, ...base, visible: pruned.accounts.length })
    process.exit(0)
  }

  if (!missing.length) {
    out({ ok: true, restored, ...base, repaired: [] })
    process.exit(0)
  }

  if (!APPLY && !PRUNE) {
    out({ ok: true, dryRun: true, ...base, repaired: [] })
    process.exit(0)
  }

  // Re-assert. Minimal payload on purpose: the account row's addons are rebuilt from the stored
  // rules by the app, and inventing addons here would be a second source of truth.
  const repaired = []
  const failed = []
  for (const accountId of missing) {
    const cred = (await db.query(
      "SELECT connection_id FROM server_credentials WHERE account_id = $1 AND credential_type = 'nuvio' LIMIT 1",
      [accountId]))[0]
    const profile = (await db.query(
      'SELECT sub, profile_index FROM account_profiles WHERE account_id = $1 LIMIT 1', [accountId]))[0]
    try {
      const res = await writeCloudState({
        db,
        decryptAtRest: (v) => decrypt(v, FALLBACK_KEYS),
        encryptAtRest: (v) => encrypt(v, FALLBACK_KEYS),
        tenantKey: process.env.AIOM_SYNC_KEY || '',
        syncUser: tenant,
        payload: {
          account_id: accountId,
          connection_id: cred?.connection_id || '',
          sub: profile?.sub || '',
          profile_index: profile?.profile_index || 1,
          name: '',
          addons: [],
          chains: [],
        },
      })
      repaired.push({ accountId, result: res.written ? 'written' : res.skipped || 'no change' })
    } catch (err) {
      failed.push({ accountId, error: err.message })
    }
  }
  out({ ok: failed.length === 0, ...base, repaired, failed })
  process.exit(failed.length ? 1 : 0)
} catch (err) {
  out({ ok: false, reason: `${err.name}: ${err.message}` })
  process.exit(2)
}
