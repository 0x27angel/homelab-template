// Spec 030 R2 — the client sync blob, readable and writable server-side.
//
// Verified against AIOManager's own bundle (app-entry-*.js) and its push handler
// (routes/sync.js), 2026-11-01:
//
//   salt      = "aiomanager-sync-key-v2"   (constant; per-device salts are local-cache only)
//   key       = PBKDF2-SHA256(password, salt, 600_000, 32 bytes)
//   data      = base64( iv[12] || AES-GCM(key, payload) )
//   payload   = **raw DEFLATE** JSON when envelope.compressed, plain JSON otherwise
//               (measured against the live blob: zlib/gzip/brotli all rejected, inflateRaw parses)
//   envelope  = { data, isEncrypted, compressed, syncSalt, syncedAt, force, contentHint,
//                 apiKeys, canonicalAddons, emptiedHubs }
//
// The envelope is then encrypted again at rest by the app (`decrypt(value, FALLBACK_KEYS)`);
// this module deliberately knows nothing about that layer — it operates on the envelope object.
import crypto from 'node:crypto'
import zlib from 'node:zlib'

export const SYNC_SALT = 'aiomanager-sync-key-v2'
export const ITERATIONS = 600000
const IV_LEN = 12
const TAG_LEN = 16

/** PBKDF2-SHA256 over the constant salt. Returns a 32-byte Buffer. */
export function deriveKey(password, salt = SYNC_SALT) {
  if (!password) throw new Error('tenant password is required')
  return crypto.pbkdf2Sync(String(password), Buffer.from(salt, 'utf8'), ITERATIONS, 32, 'sha256')
}

/** Accept either a 32-byte Buffer or its base64 form (that is what lives in sops). */
export function toKey(material) {
  if (Buffer.isBuffer(material)) {
    if (material.length !== 32) throw new Error('key must be 32 bytes')
    return material
  }
  const buf = Buffer.from(String(material || ''), 'base64')
  if (buf.length !== 32) throw new Error('key must be 32 bytes (base64)')
  return buf
}

/** base64(iv||ct||tag) -> plaintext string. */
export function decryptData(blob, key) {
  const raw = Buffer.from(String(blob), 'base64')
  if (raw.length < IV_LEN + TAG_LEN) throw new Error('blob too short')
  const iv = raw.subarray(0, IV_LEN)
  const tag = raw.subarray(raw.length - TAG_LEN)
  const body = raw.subarray(IV_LEN, raw.length - TAG_LEN)
  const d = crypto.createDecipheriv('aes-256-gcm', key, iv)
  d.setAuthTag(tag)
  return Buffer.concat([d.update(body), d.final()]).toString('utf8')
}

/** plaintext string -> base64(iv||ct||tag), fresh random IV. */
export function encryptData(text, key) {
  const iv = crypto.randomBytes(IV_LEN)
  const c = crypto.createCipheriv('aes-256-gcm', key, iv)
  const body = Buffer.concat([c.update(Buffer.from(String(text), 'utf8')), c.final()])
  return Buffer.concat([iv, body, c.getAuthTag()]).toString('base64')
}

/** Envelope -> the logical state object. */
export function readEnvelope(envelope, key) {
  if (!envelope || !envelope.data) {
    throw new Error('envelope has no data')
  }
  // The dashboard can store the payload uncompressed-less and unencrypted (zero-knowledge off).
  // Refusing that shape made the cloud-state step fail with 'envelope is not encrypted'.
  const text = envelope.isEncrypted === true ? decryptData(envelope.data, key)
    : Buffer.from(String(envelope.data), 'base64').toString('utf8')
  const json = envelope.compressed ? zlib.inflateRawSync(Buffer.from(text, 'base64')).toString('utf8')
                                   : text
  return JSON.parse(json)
}

/** Logical state object -> envelope, preserving the flags that were read. */
export function writeEnvelope(state, key, { compressed = true, syncedAt = null, encrypted = true } = {}) {
  const json = JSON.stringify(state)
  const packed = compressed ? zlib.deflateRawSync(Buffer.from(json, 'utf8')).toString('base64') : json
  const data = encrypted ? encryptData(packed, key) : Buffer.from(packed, 'utf8').toString('base64')
  return { ...(syncedAt ? { syncedAt } : {}), data, isEncrypted: encrypted, compressed }
}

/**
 * Merge one account into the logical state without touching anything else.
 * Idempotent by account id and by (sub, profileIndex) through the caller's mapping.
 */
export function mergeAccount(state, { account, apiKey, accountState, rules }) {
  if (!account || !account.id) throw new Error('account.id is required')
  const next = structuredClone(state)
  next.accounts = Array.isArray(next.accounts) ? next.accounts : []
  next.apiKeys = next.apiKeys && typeof next.apiKeys === 'object' ? next.apiKeys : {}
  next.accountStates = next.accountStates && typeof next.accountStates === 'object' ? next.accountStates : {}
  next.failover = next.failover && typeof next.failover === 'object' ? next.failover : { rules: [] }
  next.failover.rules = Array.isArray(next.failover.rules) ? next.failover.rules : []

  const at = next.accounts.findIndex((a) => a && a.id === account.id)
  if (at >= 0) next.accounts[at] = { ...next.accounts[at], ...account }
  else next.accounts.push(account)

  if (apiKey) next.apiKeys[account.id] = apiKey
  if (accountState) next.accountStates[account.id] = accountState
  for (const rule of rules || []) {
    const i = next.failover.rules.findIndex((r) => r && r.id === rule.id)
    if (i >= 0) next.failover.rules[i] = { ...next.failover.rules[i], ...rule }
    else next.failover.rules.push(rule)
  }
  return next
}

/** True when a rerun would create a second row for the same Nuvio identity. */
export function hasDuplicateIdentity(state, account, profileIndex) {
  const sub = account?.sub || account?.nuvioUserId
  if (!sub) return false
  return (state.accounts || []).some((a) => a && a.id !== account.id
    && (a.sub === sub || a.nuvioUserId === sub)
    && Number(a.profileIndex ?? 1) === Number(profileIndex ?? 1))
}
