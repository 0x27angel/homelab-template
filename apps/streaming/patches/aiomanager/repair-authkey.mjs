// Repairs the stored tenant blob in place: managed accounts must carry authKey '' (a non-empty
// authKey is what makes the dashboard treat the account as a Stremio session).
// Archives the previous row into kv_store_history first; rollback is that row.
import { decrypt, encrypt } from '/app/server/crypto.js'
import { PRIMARY_KEY, FALLBACK_KEYS } from '/app/server/keys.js'
import { readEnvelope, writeEnvelope, toKey } from '/app/server/routes/sync-blob.js'
import Database from '/app/server/node_modules/better-sqlite3/lib/index.js'

const TEN = '00000000-0000-4000-8000-000000000023'
const db = new Database('/app/data/aio.db')
const key = toKey(process.env.AIOM_SYNC_KEY)

const row = db.prepare('select value, password, updated_at, content_hash from kv_store where key = ?').get(TEN)
const outer = JSON.parse(decrypt(row.value, FALLBACK_KEYS))
const state = readEnvelope({ ...outer, isEncrypted: outer.isEncrypted !== false }, key)

const managed = new Set(db.prepare('select account_id from account_profiles where sync_user = ?')
  .all(TEN).map((r) => r.account_id))
let corrected = 0
state.accounts = state.accounts.map((a) => {
  if (managed.has(a?.id) && a.authKey) { corrected += 1; return { ...a, authKey: '' } }
  return a
})
if (!corrected) { console.log('nothing to repair'); process.exit(0) }

const now = Date.now()
db.prepare(`INSERT INTO kv_store_history (key, value, password, updated_at, content_hash, archived_at)
            VALUES (?, ?, ?, ?, ?, ?)`).run(TEN, row.value, row.password, row.updated_at, row.content_hash, now)

const next = writeEnvelope(state, key, { compressed: outer.compressed !== false })
const stored = { ...outer, ...next, syncedAt: new Date(now).toISOString() }
db.prepare('update kv_store set value = ?, updated_at = ?, content_hash = NULL where key = ?')
  .run(encrypt(JSON.stringify(stored), PRIMARY_KEY), now, TEN)

const check = readEnvelope({ ...JSON.parse(decrypt(
  db.prepare('select value from kv_store where key = ?').get(TEN).value, FALLBACK_KEYS)) }, key)
console.log('corrected:', corrected,
  '| example authKey len:', (check.accounts.find((a) => String(a.id).startsWith('2ab77361'))?.authKey || '').length,
  '| accounts:', check.accounts.length,
  '| archived previous row at', new Date(now).toISOString())
