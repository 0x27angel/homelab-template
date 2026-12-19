// Proves the authKey repair transforms a real stored blob correctly, before relying on it in
// the push path. Read-only against kv_store: it never writes the row back.
import { decrypt } from '/app/server/crypto.js'
import { FALLBACK_KEYS } from '/app/server/keys.js'
import { readEnvelope, writeEnvelope, toKey } from '/app/server/routes/sync-blob.js'
import Database from '/app/server/node_modules/better-sqlite3/lib/index.js'

const TEN = '00000000-0000-4000-8000-000000000023'
const db = new Database('/app/data/aio.db', { readonly: true })
const key = toKey(process.env.AIOM_SYNC_KEY)

const row = db.prepare('select value from kv_store where key = ?').get(TEN)
const outer = JSON.parse(decrypt(row.value, FALLBACK_KEYS))
const env = { data: outer.data, compressed: outer.compressed, isEncrypted: outer.isEncrypted !== false }
const state = readEnvelope(env, key)

const managed = new Set(db.prepare('select account_id from account_profiles where sync_user = ?')
  .all(TEN).map((r) => r.account_id))

const before = state.accounts.map((a) => `${String(a.id).slice(0, 8)}:${(a.authKey || '').length}`)
let corrected = 0
state.accounts = state.accounts.map((a) => {
  if (managed.has(a?.id) && a.authKey) { corrected += 1; return { ...a, authKey: '' } }
  return a
})
const next = writeEnvelope(state, key, { compressed: outer.compressed !== false })
const roundTrip = readEnvelope({ ...next }, key)

console.log('managed accounts:', managed.size, '| corrected:', corrected)
console.log('before:', before.join(' '))
console.log('after :', roundTrip.accounts.map((a) => `${String(a.id).slice(0, 8)}:${(a.authKey || '').length}`).join(' '))
console.log('accounts preserved:', roundTrip.accounts.length === state.accounts.length,
  '| compressed:', next.compressed, '| payload len:', String(next.data).length)
console.log(corrected > 0 && roundTrip.accounts.every((a) => !managed.has(a.id) || !a.authKey)
  ? 'RESULT: GREEN — the repair works on real data'
  : 'RESULT: RED — repair did nothing')
