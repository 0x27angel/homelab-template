// Spec 030 R2 — writeCloudState against a temp sqlite. The at-rest layer is faked (base64) so the
// test needs no app key; the client layer is the real thing.
import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import crypto from 'node:crypto'
import Database from '/app/server/node_modules/better-sqlite3/lib/index.js'
import { writeEnvelope, readEnvelope, deriveKey } from './sync-blob.js'
import { writeCloudState, readCloudState } from './internal-chain-blob.js'

const KEY = deriveKey('test-password')
const SYNC_USER = 'tenant-1'
const PAYLOAD = {
  account_id: 'acct-2', sub: 'sub-2', profile_index: 1, name: 'Two', email: 'two@example.com',
  nuvio_auth_key: 'tok', refresh_token: 'r', expires_at: null, profile_id: 'p', connection_id: 'c2',
  addons: [{ transportUrl: 'https://a.example/m.json', manifestId: 'a', manifest: {}, flags: {}, metadata: {} }],
  chains: [{ urls: ['https://a.example/m.json', 'https://b.example/m.json'] }],
}

function makeDb(envelopeObject) {
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'blob-')), 'db.sqlite')
  const client = new Database(file)
  client.exec(`CREATE TABLE kv_store (key TEXT PRIMARY KEY, value TEXT, password TEXT, updated_at INTEGER, content_hash TEXT, content_hint TEXT, credential_epoch INTEGER);
               CREATE TABLE kv_store_history (key TEXT, value TEXT, password TEXT, updated_at INTEGER, content_hash TEXT, archived_at INTEGER);`)
  const stored = JSON.stringify(envelopeObject)
  client.prepare('INSERT INTO kv_store (key, value, password, updated_at, content_hash) VALUES (?,?,?,?,?)')
    .run(SYNC_USER, Buffer.from(stored).toString('base64'), 'pw', 1, 'oldhash')
  const db = {
    get: async (sql, params) => client.prepare(sql.replace(/\$\d/g, '?')).get(...params),
    run: async (sql, params) => client.prepare(sql.replace(/\$\d/g, '?')).run(...params),
    query: async (sql, params) => client.prepare(sql.replace(/\$\d/g, '?')).all(...(params || [])),
  }
  return { client, db }
}
const atRest = {
  decryptAtRest: (v) => Buffer.from(v, 'base64').toString('utf8'),
  encryptAtRest: (v) => Buffer.from(String(v), 'utf8').toString('base64'),
}
const STATE = { version: '2.0.0', accounts: [{ id: 'acct-1', name: 'One', sub: 'sub-1', profileIndex: 1 }], apiKeys: { 'acct-1': 'k1' }, failover: { rules: [] }, settings: { theme: 'dark' } }
const envelope = () => ({ ...writeEnvelope(STATE, KEY, { compressed: true }), syncedAt: 'then', apiKeys: STATE.apiKeys, canonicalAddons: {} })

test('the merge writes the account and archives the previous row', async () => {
  const { client, db } = makeDb(envelope())
  const out = await writeCloudState({ db, ...atRest, tenantKey: KEY.toString('base64'), syncUser: SYNC_USER, payload: PAYLOAD, now: 1000 })
  assert.equal(out.written, true)
  assert.equal(out.accounts, 2)

  const row = client.prepare('SELECT value, content_hash FROM kv_store WHERE key = ?').get(SYNC_USER)
  const state = readEnvelope(JSON.parse(atRest.decryptAtRest(row.value)), KEY)
  assert.deepEqual(state.accounts.map((a) => a.id), ['acct-1', 'acct-2'])
  assert.deepEqual(state.settings, STATE.settings, 'unrelated state survives the round trip')
  assert.equal(state.apiKeys['acct-2'], undefined, 'no apiKey is invented; the app owns those')

  const hist = client.prepare('SELECT count(*) AS n FROM kv_store_history').get()
  assert.equal(hist.n, 1, 'the previous row is recoverable')
  assert.notEqual(row.content_hash, 'oldhash')
})

test('a second run for the same identity is refused and writes nothing', async () => {
  const { client, db } = makeDb(envelope())
  const state = { ...STATE, accounts: [{ id: 'acct-1', name: 'One', sub: 'sub-2', profileIndex: 1 }] }
  client.prepare('DELETE FROM kv_store').run()
  client.prepare('INSERT INTO kv_store (key, value, updated_at) VALUES (?,?,?)')
    .run(SYNC_USER, Buffer.from(JSON.stringify(writeEnvelope(state, KEY))).toString('base64'), 1)
  const before = client.prepare('SELECT value FROM kv_store').get().value
  const out = await writeCloudState({ db, ...atRest, tenantKey: KEY.toString('base64'), syncUser: SYNC_USER, payload: PAYLOAD, now: 1000 })
  assert.equal(out.skipped, 'duplicate account')
  assert.equal(client.prepare('SELECT value FROM kv_store').get().value, before)
})

test('no tenant key or no row means no write, never a throw', async () => {
  const { client, db } = makeDb(envelope())
  const a = await writeCloudState({ db, ...atRest, tenantKey: '', syncUser: SYNC_USER, payload: PAYLOAD })
  assert.equal(a.skipped, 'no tenant key')
  const b = await writeCloudState({ db, ...atRest, tenantKey: KEY.toString('base64'), syncUser: 'nobody', payload: PAYLOAD })
  assert.equal(b.skipped, 'no cloud state')
  assert.equal(client.prepare('SELECT count(*) AS n FROM kv_store_history').get().n, 0)
})

test('re-applying the same account does not duplicate the row', async () => {
  const { client, db } = makeDb(envelope())
  await writeCloudState({ db, ...atRest, tenantKey: KEY.toString('base64'), syncUser: SYNC_USER, payload: PAYLOAD, now: 1000 })
  await writeCloudState({ db, ...atRest, tenantKey: KEY.toString('base64'), syncUser: SYNC_USER, payload: PAYLOAD, now: 2000 })
  const row = client.prepare('SELECT value FROM kv_store WHERE key = ?').get(SYNC_USER)
  const state = readEnvelope(JSON.parse(Buffer.from(row.value, 'base64').toString('utf8')), KEY)
  assert.equal(state.accounts.length, 2, 'one row per account, however many runs')
  assert.equal(state.failover.rules.length, 1, 'rules are replaced, not appended')
})

// Spec 032 T4 — the read-back that decides "visible in AIOManager". Written because the write's
// own return value is not evidence: only the same decrypt the dashboard performs is.
test('readCloudState returns the account list after a write, and names the tenant row', async () => {
  const { db } = makeDb(envelope())
  await writeCloudState({ db, ...atRest, tenantKey: KEY.toString('base64'), syncUser: SYNC_USER, payload: PAYLOAD, now: 1000 })
  const out = await readCloudState({ db, decryptAtRest: atRest.decryptAtRest, tenantKey: KEY.toString('base64'), syncUser: SYNC_USER })
  assert.equal(out.skipped, undefined)
  assert.deepEqual(out.accounts.map((a) => a.id).sort(), ['acct-1', 'acct-2'])
})

test('readCloudState reports a skip instead of throwing when the key is absent or wrong', async () => {
  const { db } = makeDb(envelope())
  const noKey = await readCloudState({ db, decryptAtRest: atRest.decryptAtRest, tenantKey: '', syncUser: SYNC_USER })
  assert.equal(noKey.skipped, 'no tenant key')
  const wrongKey = await readCloudState({ db, decryptAtRest: atRest.decryptAtRest, tenantKey: deriveKey('other').toString('base64'), syncUser: SYNC_USER })
  assert.match(String(wrongKey.skipped), /not server-readable/)
})

// Spec 033 — a purged account cannot be written back, and cannot survive a write aimed at someone
// else. Tombs live in kv_store, so they survive restarts and image rebuilds.
function tombstone(client, ids) {
  client.prepare('INSERT INTO kv_store (key, value, password, updated_at, content_hash) VALUES (?,?,?,?,?)')
    .run('tombstones:purged_accounts', JSON.stringify(ids), 'pw', 1, 'h')
}

test('a tombstoned account is refused by the writer', async () => {
  const { client, db } = makeDb(envelope())
  tombstone(client, ['acct-2'])
  const out = await writeCloudState({ db, ...atRest, tenantKey: KEY.toString('base64'), syncUser: SYNC_USER, payload: PAYLOAD, now: 2000 })
  assert.equal(out.written, false)
  assert.equal(out.skipped, 'tombstoned')
  const state = readEnvelope(JSON.parse(atRest.decryptAtRest(
    client.prepare('SELECT value FROM kv_store WHERE key = ?').get(SYNC_USER).value)), KEY)
  assert.deepEqual(state.accounts.map((a) => a.id), ['acct-1'], 'nothing was added')
  assert.equal(client.prepare('SELECT count(*) AS n FROM kv_store_history').get().n, 0, 'no row was archived for a refused write')
})

test('the guard is not a blanket refusal', async () => {
  const { client, db } = makeDb(envelope())
  tombstone(client, ['someone-else'])
  const out = await writeCloudState({ db, ...atRest, tenantKey: KEY.toString('base64'), syncUser: SYNC_USER, payload: PAYLOAD, now: 3000 })
  assert.equal(out.written, true, 'an untombstoned account still lands')
  assert.equal(out.accounts, 2)
})

test('a stale full-state push loses the tombstoned account instead of restoring it', async () => {
  const { client, db } = makeDb(envelope()) // blob already holds acct-1
  tombstone(client, ['acct-1'])
  const out = await writeCloudState({ db, ...atRest, tenantKey: KEY.toString('base64'), syncUser: SYNC_USER, payload: PAYLOAD, now: 4000 })
  assert.equal(out.written, true)
  assert.deepEqual(out.dropped, ['acct-1'], 'the writer reports what it stripped')
  const state = readEnvelope(JSON.parse(atRest.decryptAtRest(
    client.prepare('SELECT value FROM kv_store WHERE key = ?').get(SYNC_USER).value)), KEY)
  assert.deepEqual(state.accounts.map((a) => a.id), ['acct-2'], 'the purged account does not come back')
  assert.equal(state.apiKeys['acct-1'], undefined, 'its api key goes with it')
})
