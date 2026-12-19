// ADR 028 follow-up — make a Managed Account appear in AIOManager's own account list.
//
// The dashboard's account count comes from the tenant's client-state row in kv_store: its
// server-readable fields `canonicalAddons` and `apiKeys` are keyed by account id. The heavy
// `data` field is end-to-end encrypted by the client (isEncrypted + secret salt) and is left
// completely untouched — this script only merges the two plaintext maps.
//
//   node register-client-state.js <accountId>          # dry run
//   APPLY=1 node register-client-state.js <accountId>  # write (backs up the row first)
//
// Idempotent: an account already present in either map is left alone.
const crypto = require('crypto')
const fs = require('fs')
const Database = require('/app/server/node_modules/better-sqlite3')

const ACCOUNT = process.argv.find((a) => /^[0-9a-f-]{36}$/.test(a))
const APPLY = process.env.APPLY === '1'
const SYNC = process.env.AIOM_SYNC_USER || '00000000-0000-4000-8000-000000000023'
const db = new Database('/app/data/aio.db')
const key = crypto.createHash('sha256').update(process.env.ENCRYPTION_KEY).digest()

function decField(value) {
    const p = String(value).split(':') // iv:ciphertext:authTag
    const d = crypto.createDecipheriv('aes-256-gcm', key, Buffer.from(p[0], 'base64'))
    d.setAuthTag(Buffer.from(p[2], 'base64'))
    return Buffer.concat([d.update(Buffer.from(p[1], 'base64')), d.final()])
}
function encField(buf) {
    const iv = crypto.randomBytes(12)
    const c = crypto.createCipheriv('aes-256-gcm', key, iv)
    const ct = Buffer.concat([c.update(buf), c.final()])
    return [iv.toString('base64'), ct.toString('base64'), c.getAuthTag().toString('base64')].join(':')
}

if (!ACCOUNT) { console.error('usage: register-client-state.js <accountId>'); process.exit(2) }

const row = db.prepare('select value from kv_store where key = ?').get(SYNC)
if (!row) { console.error('no client state row'); process.exit(1) }
const state = JSON.parse(decField(row.value).toString())

const canon = db.prepare('select addon_list from account_canonical_addons where account_id = ?').get(ACCOUNT)
if (!canon) { console.error('no canonical row for that account'); process.exit(1) }
const addons = JSON.parse(decField(canon.addon_list).toString())

state.canonicalAddons = state.canonicalAddons || {}
state.apiKeys = state.apiKeys || {}
const haveCanon = Boolean(state.canonicalAddons[ACCOUNT])
const haveKey = Boolean(state.apiKeys[ACCOUNT])

console.log('client state accounts:', Object.keys(state.canonicalAddons).length)
console.log('already in canonicalAddons:', haveCanon, '| already in apiKeys:', haveKey)
console.log('addons to merge:', addons.length, addons.map((a) => String(a.transportUrl || '').split('/')[2]).join(' '))

if (haveCanon && haveKey) { console.log('nothing to do'); process.exit(0) }
if (!APPLY) { console.log('dry run — pass APPLY=1 to write'); process.exit(0) }

const backup = `/app/data/kv-backup-${SYNC}-${Date.now()}.txt`
fs.writeFileSync(backup, row.value, { mode: 0o600 })
console.log('backup:', backup)

// 36 chars, same shape as the client's own keys; the hash the API uses is derived from this.
state.canonicalAddons[ACCOUNT] = addons
if (!haveKey) state.apiKeys[ACCOUNT] = crypto.randomBytes(27).toString('base64url')

db.prepare('update kv_store set value = ? where key = ?').run(encField(Buffer.from(JSON.stringify(state))), SYNC)

// read back
const after = JSON.parse(decField(db.prepare('select value from kv_store where key = ?').get(SYNC).value).toString())
console.log('now accounts:', Object.keys(after.canonicalAddons).length)
console.log('account present:', Boolean(after.canonicalAddons[ACCOUNT]), '| api key present:', Boolean(after.apiKeys[ACCOUNT]))
console.log('data field untouched:', after.data === state.data, '| contentHint untouched:', after.contentHint === state.contentHint)
