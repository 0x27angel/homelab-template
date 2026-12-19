// ADR 028 T1 tests: resolve-or-create, with the app's endpoint faked.
// The DB is a temp sqlite; crypto is identity; `post` records what would be sent.
import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import Database from '/app/server/node_modules/better-sqlite3/lib/index.js'
import { ensureAccount, ensureAndRegister, ensureProfileTable } from '/app/server/routes/internal-chain-account.js'

const WATCHLY = 'https://watchly.example.com/new-token/manifest.json'
const AIOM_P = 'https://aiometadata.example.com/stremio/aaaa1111/pw/manifest.json'
const AIOM_B = 'https://aiometadatafortheweebs.midnightignite.me/stremio/bbbb2222/pw/manifest.json'
const AIOS_P = 'https://aiostreams.example.com/stremio/shared/pw/manifest.json'
const SUBS = 'https://opensubtitles-v3.strem.io/manifest.json'
const CHAINS = [
    { urls: [AIOM_P, AIOM_B], active: AIOM_P },
    { urls: [AIOS_P], active: AIOS_P },
]
const ROWS = [
    { name: 'Watchly', url: WATCHLY },
    { name: 'AIOMetadata', url: AIOM_P },
    { name: 'OpenSubtitles v3', url: SUBS },
]
const SYNC_USER = '00000000-0000-4000-8000-000000000023'
const SUB = '00000000-0000-4000-8000-000000000029'

function fixture() {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'acct-test-'))
    const sdb = new Database(path.join(dir, 'aio.db'))
    sdb.exec(`
        CREATE TABLE account_canonical_addons (account_id TEXT, sync_user TEXT, addon_list TEXT, updated_at INTEGER);
        -- id is the primary key in production; without it INSERT OR REPLACE appends a second row
        -- and every read keeps returning the stale one.
        CREATE TABLE server_credentials (id TEXT PRIMARY KEY, sync_user TEXT, account_id TEXT,
            account_name TEXT, auth_key TEXT, updated_at INTEGER, connection_id TEXT, credential_type TEXT);
        CREATE TABLE autopilot_rules (id TEXT, account_id TEXT, name TEXT, auth_key TEXT, priority_chain TEXT,
            addon_list TEXT, active_url TEXT, is_active INTEGER, is_automatic INTEGER, updated_at INTEGER,
            owner_sync_user TEXT, platform TEXT, connection_id TEXT);
    `)
    const adapter = {
        query: async (sql, params = []) => sdb.prepare(sql.replace(/\$\d+/g, '?')).all(...params),
        run: async (sql, params = []) => ({ changes: sdb.prepare(sql.replace(/\$\d+/g, '?')).run(...params).changes }),
    }
    sdb.prepare('INSERT INTO server_credentials VALUES (?,?,?,?,?,?,?,?)')
        .run(`${SYNC_USER}:existing`, SYNC_USER, 'existing-acct', 'Existing', 'x', 1, 'c0', 'nuvio')
    const posts = []
    const post = async (url, payload) => {
        posts.push({ url, payload })
        if (url === '/api/credentials/sync') {
            for (const acc of payload.accounts) {
                sdb.prepare('INSERT OR REPLACE INTO server_credentials VALUES (?,?,?,?,?,?,?,?)')
                    .run(`${SYNC_USER}:${acc.accountId}`, SYNC_USER, acc.accountId, acc.accountName, 'x', 1, acc.connectionId, 'nuvio')
            }
            // mimic the prune: anything not in allAccountIds disappears
            for (const row of sdb.prepare('select account_id from server_credentials').all()) {
                if (!payload.allAccountIds.includes(row.account_id)) {
                    sdb.prepare('delete from server_credentials where account_id = ?').run(row.account_id)
                }
            }
            return { ok: true }
        }
        // mimic /api/autopilot/sync-batch: per-rule ok, and create the rules like upsertRuleRecord does
        for (const rule of payload) {
            sdb.prepare(`INSERT INTO autopilot_rules (id, account_id, name, auth_key, priority_chain, addon_list,
                active_url, is_active, is_automatic, updated_at, owner_sync_user, platform, connection_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)`).run(
                rule.id, rule.accountId, rule.name, rule.authKey, JSON.stringify(rule.priorityChain),
                JSON.stringify(rule.addonList), rule.activeUrl, rule.is_active, rule.is_automatic, Date.now(),
                SYNC_USER, rule.platform, rule.connectionId)
        }
        return { ok: true, results: payload.map((r) => ({ id: r.id, ok: true })) }
    }
    const io = {
        db: adapter, encrypt: (s) => s, decrypt: (s) => (s == null ? null : s), key: 'k',
        backupDir: dir, writeFile: fs.writeFileSync, nowMs: 1000, post, sdb, posts,
    }
    return io
}

const base = (io, over = {}) => ({
    db: io.db, decrypt: io.decrypt, encrypt: (v) => v, key: 'k', syncUser: SYNC_USER, sub: SUB, profileIndex: 1,
    watchlyUrl: WATCHLY, chains: CHAINS, addonList: ROWS, authKey: 'nuvio-token', post: io.post, now: 1000, ...over,
})

test.beforeEach(async () => {})

test('creates an account through the app endpoint with inactive rules', async () => {
    const io = fixture()
    await ensureProfileTable(io.db)
    const out = await ensureAccount(base(io))
    assert.equal(out.created, true)
    assert.match(out.accountId, /^[0-9a-f-]{36}$/)

    assert.equal(io.posts.length, 1, 'one batch call; the credential is a single INSERT, not a pruning sync')
    assert.equal(io.posts[0].url, '/api/autopilot/sync-batch')
    const sent = io.posts[0].payload
    assert.equal(sent.length, 2, 'one rule per chain: metadata pair and streams pair')
    assert.ok(sent.every((r) => r.is_active === 0), 'rules must be created inactive')
    assert.ok(sent.every((r) => r.platform === 'nuvio'))

    const canon = io.sdb.prepare('select account_id from account_canonical_addons').all()
    assert.deepEqual(canon.map((r) => r.account_id), [out.accountId])
    const map = io.sdb.prepare('select sub, profile_index from account_profiles').all()
    assert.deepEqual(map, [{ sub: SUB, profile_index: 1 }])

    const creds = io.sdb.prepare('select account_id from server_credentials').all()
    assert.deepEqual(creds.map((r) => r.account_id), ['existing-acct'],
                     'registration no longer writes credentials: AIOManager\'s own auth endpoints own the session')
})

test('a second ensure finds the mapping and does not create again', async () => {
    const io = fixture()
    await ensureProfileTable(io.db)
    const first = await ensureAccount(base(io))
    const second = await ensureAccount(base(io))
    assert.equal(second.accountId, first.accountId)
    assert.equal(second.created, false)
    assert.equal(second.reason, 'mapped')
    assert.equal(io.posts.length, 1, 'no second rule batch')
})

test('an existing canonical row carrying the Watchly URL is adopted, not duplicated', async () => {
    const io = fixture()
    await ensureProfileTable(io.db)
    io.sdb.prepare('INSERT INTO account_canonical_addons VALUES (?,?,?,?)')
        .run('legacy-acct', SYNC_USER, JSON.stringify([{ transportUrl: WATCHLY, metadata: {} }]), 1)
    const out = await ensureAccount(base(io))
    assert.equal(out.accountId, 'legacy-acct')
    assert.equal(out.created, false)
    assert.equal(out.reason, 'watchly')
    assert.equal(io.posts.length, 0)
    assert.equal(io.sdb.prepare('select count(*) c from account_profiles').get().c, 1)
})

test('a canonical row mapped to another profile is refused', async () => {
    const io = fixture()
    await ensureProfileTable(io.db)
    io.sdb.prepare('INSERT INTO account_canonical_addons VALUES (?,?,?,?)')
        .run('legacy-acct', SYNC_USER, JSON.stringify([{ transportUrl: WATCHLY, metadata: {} }]), 1)
    io.sdb.prepare('INSERT INTO account_profiles VALUES (?,?,?,?,?)').run('legacy-acct', SYNC_USER, SUB, 2, 1)
    const out = await ensureAccount(base(io))
    assert.equal(out.accountId, null)
    assert.match(out.reason, /another profile/)
    assert.equal(io.posts.length, 0)
})

test('refuses to create without a Nuvio auth key', async () => {
    const io = fixture()
    await ensureProfileTable(io.db)
    const out = await ensureAccount(base(io, { authKey: '' }))
    assert.equal(out.accountId, null)
    assert.match(out.reason, /auth key/)
    assert.equal(io.posts.length, 0)
})

test('a failed rule creation writes nothing', async () => {
    const io = fixture()
    await ensureProfileTable(io.db)
    const out = await ensureAccount(base(io, {
        post: async () => ({ ok: false, results: [{ id: 'x', ok: false, error: 'Forbidden' }] }),
    }))
    assert.equal(out.accountId, null)
    assert.match(out.reason, /rule creation failed/)
    assert.equal(io.sdb.prepare('select count(*) c from account_canonical_addons').get().c, 0)
    assert.equal(io.sdb.prepare('select count(*) c from account_profiles').get().c, 0)
})

test('ensureAndRegister writes the chain and activates the rules', async () => {
    const io = fixture()
    await ensureProfileTable(io.db)
    const out = await ensureAndRegister({
        db: io.db, encrypt: io.encrypt, decrypt: io.decrypt, key: 'k',
        backupDir: io.backupDir, writeFile: io.writeFile, nowMs: 2000, post: io.post,
        payload: { syncUser: SYNC_USER, sub: SUB, profileIndex: 1, watchlyUrl: WATCHLY,
                   chains: CHAINS, rows: ROWS, addonList: ROWS, authKey: 'nuvio-token' },
    })
    assert.equal(out.accountId !== null, true, JSON.stringify(out))
    assert.equal(out.created, true)
    const rules = io.sdb.prepare('select is_active, addon_list, priority_chain from autopilot_rules').all()
    assert.equal(rules.length, 2, 'two chains, two rules')
    assert.ok(rules.every((r) => r.is_active === 1), 'register is what turns the rules on')
    const list = JSON.parse(rules[0].addon_list)
    assert.equal(list.length, ROWS.length)
    assert.equal(list[0].transportUrl, WATCHLY)
})

