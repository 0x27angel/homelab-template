// T0 tests: the admin read model. Temp sqlite, identity crypto, no network.
import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import Database from '/app/server/node_modules/better-sqlite3/lib/index.js'
import { listAccounts } from '/app/server/routes/internal-chain-list.js'

const WATCHLY = 'https://watchly.example.com/tok/manifest.json'
const AIOM_P = 'https://aiometadata.example.com/stremio/aaaa/pw/manifest.json'
const AIOM_B = 'https://aiometadatafortheweebs.midnightignite.me/stremio/bbbb/pw/manifest.json'
const AIOS_P = 'https://aiostreams.example.com/stremio/shared/pw/manifest.json'
const SUBS = 'https://opensubtitles-v3.strem.io/manifest.json'
const ROWS = [WATCHLY, AIOM_P, AIOS_P, SUBS]

function fixture() {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'list-test-'))
    const sdb = new Database(path.join(dir, 'aio.db'))
    sdb.exec(`
        CREATE TABLE account_canonical_addons (account_id TEXT, sync_user TEXT, addon_list TEXT, updated_at INTEGER);
        CREATE TABLE account_profiles (account_id TEXT PRIMARY KEY, sync_user TEXT, sub TEXT, profile_index INTEGER, created_at INTEGER);
        CREATE TABLE server_credentials (id TEXT, sync_user TEXT, account_id TEXT, account_name TEXT, auth_key TEXT,
            updated_at INTEGER, connection_id TEXT, credential_type TEXT);
        CREATE TABLE autopilot_rules (id TEXT, account_id TEXT, name TEXT, auth_key TEXT, priority_chain TEXT,
            addon_list TEXT, active_url TEXT, is_active INTEGER, is_automatic INTEGER, updated_at INTEGER,
            owner_sync_user TEXT, platform TEXT, connection_id TEXT);
        CREATE TABLE autopilot_rule_stats (account_id TEXT, updated_at INTEGER);
    `)
    const adapter = {
        query: async (sql, params = []) => sdb.prepare(sql.replace(/\$\d+/g, '?')).all(...params),
        run: async (sql, params = []) => ({ changes: sdb.prepare(sql.replace(/\$\d+/g, '?')).run(...params).changes }),
    }
    return { dir, sdb, db: adapter, decrypt: (v) => v, key: 'k' }
}

function seed(io, { id, sub, profile, name, rows = ROWS, chains, active = 1, statsAt = null }) {
    io.sdb.prepare('INSERT INTO account_canonical_addons VALUES (?,?,?,?)')
        .run(id, 'tenant', JSON.stringify(rows.map((url) => ({ transportUrl: url, metadata: {} }))), 100)
    if (sub) io.sdb.prepare('INSERT INTO account_profiles VALUES (?,?,?,?,?)').run(id, 'tenant', sub, profile, 1)
    io.sdb.prepare('INSERT INTO server_credentials VALUES (?,?,?,?,?,?,?,?)')
        .run(`tenant:${id}`, 'tenant', id, name, 'cipher', 1, 'c1', 'nuvio')
    chains.forEach((chain, i) => {
        io.sdb.prepare('INSERT INTO autopilot_rules VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)')
            .run(`${id}-r${i}`, id, `chain-${i + 1}`, 'cipher', JSON.stringify(chain), JSON.stringify([]),
                 chain[0], active, 1, 100, 'tenant', 'nuvio', 'c1')  // identity crypto: plain and encrypted are the same
    })
    if (statsAt) io.sdb.prepare('INSERT INTO autopilot_rule_stats VALUES (?,?)').run(id, statsAt)
}

test('healthy account: identity, chains, no drift', async () => {
    const io = fixture()
    seed(io, { id: 'acct-1', sub: 'sub-1', profile: 1, name: 'example', statsAt: 555,
               chains: [[AIOM_P, AIOM_B], [AIOS_P]] })
    const out = await listAccounts(io)
    assert.equal(out.accounts.length, 1)
    const a = out.accounts[0]
    assert.equal(a.sub, 'sub-1')
    assert.equal(a.profile_index, 1)
    assert.equal(a.account_name, 'example')
    assert.equal(a.addon_count, 4)
    assert.equal(a.last_enforced_at, 555)
    assert.equal(a.rules.length, 2)
    assert.deepEqual(a.rules[0].chain, [AIOM_P, AIOM_B])
    assert.equal(a.rules[0].is_active, true)
    assert.equal(a.drift, null)
})

test('no secret is ever returned', async () => {
    const io = fixture()
    seed(io, { id: 'acct-1', sub: 'sub-1', profile: 1, name: 'example', chains: [[AIOM_P], [AIOS_P]] })
    const json = JSON.stringify(await listAccounts(io))
    for (const forbidden of ['auth_key', 'api_key', 'cipher', 'secret', 'token']) {
        assert.equal(json.includes(forbidden), false, `payload must not contain ${forbidden}`)
    }
})

test('paused account reports paused, not healthy', async () => {
    const io = fixture()
    seed(io, { id: 'acct-2', sub: 'sub-2', profile: 1, name: 'paused', active: 0, chains: [[AIOM_P], [AIOS_P]] })
    const a = (await listAccounts(io)).accounts[0]
    assert.equal(a.drift, 'paused')
    assert.equal(a.rules.every((r) => r.is_active === false), true)
})

test('both rules on one chain is drift', async () => {
    const io = fixture()
    seed(io, { id: 'acct-3', sub: 'sub-3', profile: 2, name: 'clobbered', chains: [[AIOM_P], [AIOM_P]] })
    const a = (await listAccounts(io)).accounts[0]
    assert.equal(a.drift, 'both rules on one chain')
})

test('an addon outside every chain is drift', async () => {
    const io = fixture()
    seed(io, { id: 'acct-4', sub: 'sub-4', profile: 1, name: 'stray',
               rows: [...ROWS, 'https://aiometadata.example.com/stremio/other-member/pw/manifest.json'],
               chains: [[AIOM_P, AIOM_B], [AIOS_P]] })
    const a = (await listAccounts(io)).accounts[0]
    assert.equal(a.drift, 'addon outside every chain')
})

test('unreadable canonical list degrades instead of throwing', async () => {
    const io = fixture()
    io.sdb.prepare('INSERT INTO account_canonical_addons VALUES (?,?,?,?)').run('acct-5', 'tenant', 'not-json', 1)
    const { decrypt } = io
    const out = await listAccounts({ ...io, decrypt: (v) => { if (v === 'not-json') throw new Error('bad'); return decrypt(v) } })
    const a = out.accounts[0]
    assert.equal(a.addon_count, null)
    assert.equal(a.drift, 'unreadable')
})

test('an account with no profile row still lists', async () => {
    const io = fixture()
    seed(io, { id: 'orphan', sub: null, profile: null, name: '', chains: [[AIOM_P], [AIOS_P]] })
    const a = (await listAccounts(io)).accounts[0]
    assert.equal(a.sub, null, 'unknown owner renders, it does not disappear')
    assert.equal(a.account_id, 'orphan')
})
