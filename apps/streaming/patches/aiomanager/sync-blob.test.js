// Spec 030 R2 — unit tests for the sync blob. No network, no live data, generated keys.
import test from 'node:test'
import assert from 'node:assert/strict'
import crypto from 'node:crypto'
import zlib from 'node:zlib'
import {
  deriveKey, toKey, decryptData, encryptData, readEnvelope, writeEnvelope,
  mergeAccount, hasDuplicateIdentity, SYNC_SALT, ITERATIONS,
} from './sync-blob.js'

const KEY = crypto.createHash('sha256').update('test-key').digest()
const STATE = {
  accounts: [{ id: 'acct-1', name: 'One', addons: [], profiles: [], connections: [] }],
  apiKeys: { 'acct-1': 'key-1' },
  accountStates: { 'acct-1': { accountId: 'acct-1', installedAddons: [], lastSync: null } },
  failover: { rules: [{ id: 'r1', accountId: 'acct-1' }] },
  settings: { theme: 'dark' },
}

test('the salt and iteration count match the app', () => {
  assert.equal(SYNC_SALT, 'aiomanager-sync-key-v2')
  assert.equal(ITERATIONS, 600000)
})

test('PBKDF2 agrees with an independent implementation', () => {
  // Value computed with Python's hashlib (a different code path) on 2026-11-01:
  //   pbkdf2_hmac('sha256', b'correct horse', b'aiomanager-sync-key-v2', 600000, 32)
  const expected = 'ogjAYZv2tWkb7TLBXPnLZGsK2NWLIO2tzvfLgZxn13s='
  assert.equal(deriveKey('correct horse').toString('base64'), expected)
})

test('compression is raw DEFLATE, not zlib: the live blob proved it', () => {
  const raw = zlib.deflateRawSync(Buffer.from('{"a":1}'))
  const b64 = encryptData(raw.toString('base64'), KEY)
  const state = readEnvelope({ data: b64, isEncrypted: true, compressed: true }, KEY)
  assert.deepEqual(state, { a: 1 })
  // a zlib-wrapped payload must fail, because the app writes raw DEFLATE
  const zlibWrapped = encryptData(zlib.deflateSync(Buffer.from('{"a":1}')).toString('base64'), KEY)
  assert.throws(() => readEnvelope({ data: zlibWrapped, isEncrypted: true, compressed: true }, KEY))
})

test('a blob round-trips, compressed and not', () => {
  for (const compressed of [true, false]) {
    const env = writeEnvelope(STATE, KEY, { compressed })
    assert.equal(env.isEncrypted, true)
    assert.equal(env.compressed, compressed)
    assert.deepEqual(readEnvelope(env, KEY), STATE)
    const raw = Buffer.from(env.data, 'base64')
    assert.equal(raw.subarray(0, 12).length, 12, 'iv is 12 bytes and leads the payload')
  }
})

test('a wrong key is rejected, not silently mis-read', () => {
  const env = writeEnvelope(STATE, KEY)
  assert.throws(() => readEnvelope(env, crypto.createHash('sha256').update('other').digest()),
    /authenticate|Unsupported state|bad decrypt/i)
})

test('an unencrypted envelope is read as base64 text, and garbage is refused', () => {
  const plain = writeEnvelope(STATE, KEY, { compressed: false, encrypted: false })
  assert.deepEqual(readEnvelope(plain, KEY), STATE)
  assert.throws(() => readEnvelope({ data: 'x' }, KEY))
})

test('a short or truncated blob is refused', () => {
  assert.throws(() => decryptData('AAAA', KEY), /too short/)
  const env = writeEnvelope(STATE, KEY)
  const cut = Buffer.from(env.data, 'base64').subarray(0, 20).toString('base64')
  assert.throws(() => decryptData(cut, KEY))
})

test('toKey accepts base64 or a buffer and rejects anything else', () => {
  assert.equal(toKey(KEY.toString('base64')).length, 32)
  assert.equal(toKey(KEY).length, 32)
  assert.throws(() => toKey(Buffer.alloc(16)), /32 bytes/)
  assert.throws(() => toKey('not-base64!!'), /32 bytes/)
})

test('merge adds a new account and leaves every existing entry alone', () => {
  const next = mergeAccount(STATE, {
    account: { id: 'acct-2', name: 'Two' },
    apiKey: 'key-2',
    accountState: { accountId: 'acct-2', installedAddons: [], lastSync: null },
    rules: [{ id: 'r2', accountId: 'acct-2' }],
  })
  assert.equal(next.accounts.length, 2)
  assert.deepEqual(next.accounts[0], STATE.accounts[0])
  assert.equal(next.apiKeys['acct-2'], 'key-2')
  assert.equal(next.failover.rules.length, 2)
  assert.deepEqual(next.settings, STATE.settings, 'unrelated state is untouched')
})

test('merge is idempotent', () => {
  const once = mergeAccount(STATE, { account: { id: 'acct-2', name: 'Two' }, rules: [{ id: 'r2', accountId: 'acct-2' }] })
  const twice = mergeAccount(once, { account: { id: 'acct-2', name: 'Two' }, rules: [{ id: 'r2', accountId: 'acct-2' }] })
  assert.deepEqual(twice, once)
})

test('merge never mutates the state it was given', () => {
  const copy = structuredClone(STATE)
  mergeAccount(STATE, { account: { id: 'acct-3', name: 'Three' } })
  assert.deepEqual(STATE, copy)
})

test('a second row for the same identity is detected, an update is not', () => {
  const state = { accounts: [{ id: 'a1', sub: 'sub-1', profileIndex: 1 }] }
  assert.equal(hasDuplicateIdentity(state, { id: 'a2', sub: 'sub-1' }, 1), true)
  assert.equal(hasDuplicateIdentity(state, { id: 'a2', sub: 'sub-1' }, 2), false)
  assert.equal(hasDuplicateIdentity(state, { id: 'a1', sub: 'sub-1' }, 1), false, 'same row is an update')
  assert.equal(hasDuplicateIdentity(state, { id: 'a3' }, 1), false, 'no identity, no claim')
})

test('an unencrypted envelope round-trips (zero-knowledge off)', () => {
  const state = { version: '2.0.0', accounts: [{ id: 'a', authKey: '' }] }
  const env = writeEnvelope(state, KEY, { compressed: true, encrypted: false })
  assert.equal(env.isEncrypted, false)
  assert.deepEqual(readEnvelope(env, KEY), state)
  assert.deepEqual(readEnvelope(writeEnvelope(state, KEY, { compressed: false, encrypted: false }), KEY), state)
})
