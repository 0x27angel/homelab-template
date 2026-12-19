// Spec 030 R2 — the client-state shapes, pinned. Key sets are taken from the owner's
// 2026-11-01 export; no real values are copied, only the field names the UI requires.
import test from 'node:test'
import assert from 'node:assert/strict'
import { buildAccount, resolveConnectionId, buildRules, buildAccountState, applyAccount } from './internal-chain-blob.js'

const ADDON = {
  transportUrl: 'https://aiometadata.example.com/stremio/abc/manifest.json',
  manifestId: 'aiometadata',
  manifest: { id: 'aiometadata', name: 'AIOMetadata' },
  flags: { enabled: true },
  metadata: { customName: 'Catalogs' },
}
const PAYLOAD = {
  account_id: 'acct-9', sub: 'sub-9', profile_index: 1, name: 'Nine', email: 'nine@example.com',
  nuvio_auth_key: 'token', refresh_token: 'refresh', expires_at: '2027-01-01T00:00:00Z',
  profile_id: 'pid-1', connection_id: 'conn-9', api_key: 'k9',
  addons: [ADDON],
  chains: [
    { urls: ['https://aiometadata.example.com/x/manifest.json', 'https://pub.example/y/manifest.json'] },
    { urls: ['https://aiostreams.example.com/z/manifest.json'] },
  ],
}

test('the account object has the 16 fields the dashboard reads, being the exported 14 plus our identity markers', () => {
  assert.deepEqual(Object.keys(buildAccount(PAYLOAD, 0)).sort(), [
    'accentColor', 'addons', 'apiKey', 'authKey', 'connections', 'deletedAddons', 'emoji',
    'hideAddonPreview', 'hideLastWatched', 'hidePlatformLogos', 'id', 'name',
    'primaryConnectionId', 'profileIndex', 'profiles', 'sub',
  ].sort())
})

test('the account carries no authKey and the token lives in the connection', () => {
  const account = buildAccount(PAYLOAD, 0)
  assert.equal(account.authKey, '', 'a healthy account row has an empty authKey')
  assert.equal(account.connections[0].credentials.accessToken, PAYLOAD.nuvio_auth_key)
})

test('expiresAt is milliseconds, whatever the caller sends', () => {
  const seconds = buildAccount({ ...PAYLOAD, expires_at: 1786604076 }, 0)
  assert.equal(seconds.connections[0].credentials.expiresAt, 1786604076000)
  const ms = buildAccount({ ...PAYLOAD, expires_at: 1786604076000 }, 0)
  assert.equal(ms.connections[0].credentials.expiresAt, 1786604076000)
})

test('the connection carries exactly the exported credential fields', () => {
  const conn = buildAccount(PAYLOAD, 0).connections[0]
  assert.deepEqual(Object.keys(conn).sort(),
    ['capabilities', 'connectionType', 'credentials', 'enabled', 'id', 'platform'])
  assert.deepEqual(Object.keys(conn.credentials).sort(),
    ['accessToken', 'email', 'expiresAt', 'profileId', 'profileIndex', 'refreshToken'])
})

test('an addon keeps the canonical entry, it is not rebuilt from a url', () => {
  const a = buildAccount(PAYLOAD, 0).addons[0]
  assert.deepEqual(Object.keys(a).sort(), ['flags', 'manifest', 'manifestId', 'metadata', 'transportUrl'])
  assert.equal(a.transportUrl, ADDON.transportUrl)
  assert.deepEqual(a.metadata, ADDON.metadata)
})

test('a rule has the 14 failover fields', () => {
  const r = buildRules(PAYLOAD, 0)[0]
  assert.deepEqual(Object.keys(r).sort(), [
    'accountId', 'activeUrl', 'connectionId', 'customCheckUrls', 'id', 'isActive', 'isAutomatic',
    'lastCheck', 'notifyEnabled', 'platform', 'priorityChain', 'stabilization', 'status', 'webhookUrl',
  ].sort())
  assert.deepEqual(r.priorityChain, PAYLOAD.chains[0].urls, 'the chain is the pair, in order')
})

test('an installed addon has the 8 fields accountStates uses', () => {
  const s = buildAccountState(PAYLOAD, 0)
  assert.deepEqual(Object.keys(s).sort(), ['accountId', 'installedAddons', 'lastSync'])
  assert.deepEqual(Object.keys(s.installedAddons[0]).sort(), [
    'addonId', 'appliedTags', 'flags', 'installUrl', 'installedAt', 'installedVia',
    'savedAddonId', 'syncToLibrary',
  ].sort())
})

test('two chains become two rules, one per chain', () => {
  const rules = buildRules(PAYLOAD, 0)
  assert.equal(rules.length, 2)
  assert.equal(rules[0].activeUrl, PAYLOAD.chains[0].urls[0])
  assert.equal(rules[1].accountId, 'acct-9')
})

test('installed addons join the library instead of inventing an id', () => {
  const state = { accounts: [], apiKeys: {}, failover: { rules: [] },
    addons: { version: '1.0', savedAddons: [{ id: 'lib1', installUrl: ADDON.transportUrl, manifest: ADDON.manifest }] } }
  const { state: next } = applyAccount(state, PAYLOAD, 0)
  const installed = next.accountStates['acct-9'].installedAddons[0]
  assert.equal(installed.savedAddonId, 'lib1', 'reuses the existing library entry')
  assert.equal(installed.addonId, 'aiometadata')
  assert.equal(installed.flags.official, false)
})

test('a missing library entry is created once and reused', () => {
  const empty = { accounts: [], apiKeys: {}, failover: { rules: [] } }
  const first = applyAccount(empty, PAYLOAD, 0).state
  assert.equal(first.addons.savedAddons.length, 1)
  const again = applyAccount(first, { ...PAYLOAD, account_id: 'acct-10' }, 0).state
  assert.equal(again.addons.savedAddons.length, 1, 'same url, same library entry')
})

test('the backup addon is installed but not enabled', () => {
  const backup = { ...ADDON, metadata: { customName: 'AIOMetadata (Backup)' } }
  const state = applyAccount({ accounts: [], apiKeys: {}, failover: { rules: [] } },
    { ...PAYLOAD, addons: [backup] }, 0).state
  assert.equal(state.accountStates['acct-9'].installedAddons[0].flags.enabled, false)
})

test('applyAccount adds the row and leaves the rest of the state alone', () => {
  const state = { accounts: [{ id: 'old', name: 'Old' }], apiKeys: { old: 'k' }, failover: { rules: [] }, settings: { theme: 'dark' } }
  const { state: next, duplicate } = applyAccount(state, PAYLOAD, 0)
  assert.equal(duplicate, false)
  assert.equal(next.accounts.length, 2)
  assert.deepEqual(next.settings, state.settings)
})

test('a second row for the same Nuvio identity is refused, not added', () => {
  const state = { accounts: [{ id: 'other', sub: 'sub-9', profileIndex: 1 }], apiKeys: {}, failover: { rules: [] } }
  const { state: next, duplicate } = applyAccount(state, PAYLOAD, 0)
  assert.equal(duplicate, true)
  assert.equal(next.accounts.length, 1)
})

test('re-applying the same account updates in place', () => {
  const first = applyAccount({ accounts: [], apiKeys: {}, failover: { rules: [] } }, PAYLOAD, 0).state
  const second = applyAccount(first, { ...PAYLOAD, name: 'Renamed' }, 0).state
  assert.equal(second.accounts.length, 1)
  assert.equal(second.accounts[0].name, 'Renamed')
  assert.equal(second.failover.rules.length, 2)
})

test('a token without a refresh token still yields a connection; neither yields none', () => {
  const noRefresh = buildAccount({ ...PAYLOAD, refresh_token: null }, 0)
  assert.equal(noRefresh.connections.length, 1)
  assert.equal(noRefresh.connections[0].credentials.refreshToken, null)

  const bare = buildAccount({ ...PAYLOAD, nuvio_auth_key: '', refresh_token: null }, 0)
  assert.deepEqual(bare.connections, [])
  assert.equal(bare.primaryConnectionId, '')
})

test('the id the server registered wins over a fresh one', async () => {
  const db = { get: async () => ({ connection_id: 'conn-registered-0001' }) }
  assert.equal(await resolveConnectionId(db, { account_id: 'a', sync_user: 'u' }), 'conn-registered-0001',
    'a blob connection with any other id cannot be refreshed and reads as an expired session')
  assert.equal(await resolveConnectionId(db, { account_id: 'a', sync_user: 'u', connection_id: 'given' }), 'given')
  const broken = { get: async () => { throw new Error('no such table') } }
  const fresh = await resolveConnectionId(broken, { account_id: 'a', sync_user: 'u' })
  assert.match(fresh, /^[0-9a-f-]{36}$/, 'a fresh id beats no row at all')
})
