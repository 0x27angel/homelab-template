// Regression guard: at-rest encryption must be handed ONE key, never the fallback array.
//
// Why this test exists (2026-11-02): `writeCloudState` calls `encryptAtRest(stored)`. The route
// wired that to `encrypt(v, FALLBACK_KEYS)`. `encrypt()` derives its key with `deriveKey(secret)`,
// and a one-element array coerces to the same string as the key itself — so the unit tests, the
// fixture test and a box with a single key all pass. This box has two keys (ENCRYPTION_KEY plus
// data/server_secret.key, which keys.js appends when they differ), so the array coerced to
// "key1,key2" and the row became undecryptable. Nothing noticed until a live `sync-state` call
// actually wrote: `verify-visible` then reported `envelope has no data` for a row that had just
// been written, and the tenant blob had to be restored from kv_store_history.
//
// The test is deliberately two-sided: a behavioural half that shows the failure mode with the real
// crypto module, and a source half that fails if anyone rewires the route back to the array form.
import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { encrypt, decrypt } from '/app/server/crypto.js'

const HERE = '/tests'

test('encrypt() with a single key round-trips', () => {
  const sealed = encrypt('tenant-state', 'the-primary-key')
  assert.equal(decrypt(sealed, ['the-primary-key']), 'tenant-state')
})

test('encrypt() with the fallback ARRAY silently yields an unreadable row', () => {
  // Two keys is the real shape on this host: env key + data/server_secret.key.
  const keys = ['the-primary-key', 'the-old-file-key']
  const sealed = encrypt('tenant-state', keys)
  // decrypt() does NOT throw when every candidate fails — it returns null, which is why the
  // caller then sees `envelope has no data` instead of a decryption error. That indirection is
  // what made this look like an empty blob rather than a broken write.
  assert.equal(decrypt(sealed, keys), null, 'array-keyed ciphertext must be unreadable')
  assert.equal(decrypt(sealed, [keys[0]]), null, 'the primary alone cannot read it either')
  // The array form only looks correct while it has exactly one element.
  assert.equal(decrypt(encrypt('tenant-state', ['only-one']), ['only-one']), 'tenant-state')
})

test('the route never hands the array to encrypt()', () => {
  const src = fs.readFileSync(`${HERE}/internal-chain.js`, 'utf8')
  const bad = /\bencrypt\(\s*[A-Za-z0-9_$.]+\s*,\s*FALLBACK_KEYS\s*\)/.exec(src)
  assert.equal(bad, null, `encryptAtRest must use FALLBACK_KEYS[0], not the array: ${bad?.[0] || ''}`)
  assert.match(src, /encryptAtRest:\s*\(v\)\s*=>\s*encrypt\(\s*v\s*,\s*FALLBACK_KEYS\[0\]\s*\)/,
    'the cloud-state write path must encrypt with the primary candidate')
})
