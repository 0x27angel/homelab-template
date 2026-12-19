// Registration core tests. Run inside the aiomanager container, where better-sqlite3 and the
// mounted modules both exist:
//
//   docker exec aiomanager /nodejs/bin/node --test /app/server/routes/internal-chain.test.js
//
// Crypto is identity because the point is the write shape, not the cipher. The DB is a temp file;
// nothing here touches /app/data/aio.db.

import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import Database from '/app/server/node_modules/better-sqlite3/lib/index.js'
import { register, setPaused, resolveAccount, buildList } from '/app/server/routes/internal-chain-core.js'

const WATCHLY = 'https://watchly.example.com/tok-voiceassistant/manifest.json'
const AIOM_P = 'https://aiometadata.example.com/stremio/aaaa1111/pw/manifest.json'
const AIOM_B = 'https://aiometadatafortheweebs.midnightignite.me/stremio/bbbb2222/manifest.json'
const AIOS_P = 'https://aiostreams.example.com/stremio/shared/manifest.json'
const AIOS_B = 'https://aiostreams.fortheweak.cloud/stremio/backup/manifest.json'
const SUBS = 'https://opensubtitles-v3.strem.io/manifest.json'

const CHAINS = [
    { urls: [AIOM_P, AIOM_B], active: AIOM_P },
    { urls: [AIOS_P, AIOS_B], active: AIOS_P },
]
const ROWS = [
    { name: 'Watchly - VoiceAssistant', url: WATCHLY },
    { name: 'AIOMetadata', url: AIOM_P },
    { name: 'AIOMetadata (Backup)', url: AIOM_B },
    { name: 'AIOStreams', url: AIOS_P },
    { name: 'AIOStreams (Backup)', url: AIOS_B },
    { name: 'OpenSubtitles v3', url: SUBS },
]
const OLD = [
    { transportUrl: WATCHLY, metadata: { customName: 'Watchly - VoiceAssistant' }, flags: { enabled: true } },
    { transportUrl: 'https://aiometadata.example.com/stremio/21c2c2c1/pw/manifest.json', metadata: { customName: 'AIOMetadata' }, flags: { enabled: true } },
    { transportUrl: SUBS, metadata: { customName: 'OpenSubtitles v3' }, flags: { enabled: true } },
]

function fixture() {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'chain-test-'))
    const sdb = new Database(path.join(dir, 'aio.db'))
    sdb.exec(`
        CREATE TABLE account_canonical_addons (account_id TEXT, sync_user TEXT, addon_list TEXT, updated_at INTEGER);
        CREATE TABLE autopilot_rules (id TEXT, account_id TEXT, addon_list TEXT, priority_chain TEXT, active_url TEXT, is_active INTEGER, updated_at INTEGER);
    `)
    sdb.prepare('INSERT INTO account_canonical_addons VALUES (?,?,?,?)').run('acct1', 'sync', JSON.stringify(OLD), 1)
    sdb.prepare('INSERT INTO autopilot_rules VALUES (?,?,?,?,?,?,?)').run('ruleA', 'acct1', JSON.stringify(OLD), JSON.stringify([AIOM_P, AIOM_B]), AIOM_P, 1, 1)
    sdb.prepare('INSERT INTO autopilot_rules VALUES (?,?,?,?,?,?,?)').run('ruleB', 'acct1', JSON.stringify(OLD), JSON.stringify([AIOS_P, AIOS_B]), AIOS_P, 1, 1)
    const adapter = {
        query: async (sql, params = []) => sdb.prepare(sql.replace(/\$\d+/g, '?')).all(...params),
        run: async (sql, params = []) => ({ changes: sdb.prepare(sql.replace(/\$\d+/g, '?')).run(...params).changes }),
    }
    const files = []
    const io = {
        db: adapter,
        encrypt: (s) => s,
        decrypt: (s) => (s == null ? null : s),
        key: 'k',
        backupDir: dir,
        writeFile: async (p, body) => { files.push(p); fs.writeFileSync(p, body) },
        nowMs: 1700000000000,
    }
    return { dir, sdb, io, files }
}

const read = (sdb) => ({
    canonical: JSON.parse(sdb.prepare('SELECT addon_list FROM account_canonical_addons').get().addon_list),
    rules: sdb.prepare('SELECT * FROM autopilot_rules ORDER BY id').all(),
})

test('registration writes canonical, both rules, both chains and active_url', async () => {
    const { sdb, io } = fixture()
    const out = await register({ ...io, watchlyUrl: WATCHLY, incomingRows: ROWS, chains: CHAINS })
    assert.equal(out.changed, true)
    assert.equal(out.accountId, 'acct1')

    const state = read(sdb)
    assert.equal(state.canonical.length, 6)
    assert.deepEqual(state.canonical.map((a) => a.metadata.customName), ROWS.map((r) => r.name))

    const enabled = (url) => state.canonical.find((a) => a.transportUrl === url).flags.enabled
    assert.equal(enabled(AIOM_P), true, 'primary metadata enabled')
    assert.equal(enabled(AIOM_B), false, 'backup metadata disabled')
    assert.equal(enabled(AIOS_P), true, 'primary streams enabled')
    assert.equal(enabled(AIOS_B), false, 'backup streams disabled')
    assert.equal(enabled(SUBS), true, 'non-chain row stays enabled')

    for (const rule of state.rules) {
        assert.deepEqual(JSON.parse(rule.addon_list), state.canonical, 'rule list equals canonical')
        assert.ok([AIOM_P, AIOS_P].includes(rule.active_url), 'each rule sits on its own primary')
        assert.equal(rule.is_active, 1)
    }
    assert.deepEqual(JSON.parse(state.rules[0].priority_chain), [AIOM_P, AIOM_B])
    assert.deepEqual(JSON.parse(state.rules[1].priority_chain), [AIOS_P, AIOS_B])
})

test('an identical second registration is a no-op', async () => {
    const { sdb, io } = fixture()
    await register({ ...io, watchlyUrl: WATCHLY, incomingRows: ROWS, chains: CHAINS })
    const before = sdb.prepare('SELECT updated_at FROM autopilot_rules ORDER BY id').all()
    const out = await register({ ...io, watchlyUrl: WATCHLY, incomingRows: ROWS, chains: CHAINS, nowMs: 1700000009999 })
    assert.equal(out.changed, false)
    assert.deepEqual(sdb.prepare('SELECT updated_at FROM autopilot_rules ORDER BY id').all(), before)
})

test('unknown Watchly URL writes nothing', async () => {
    const { sdb, io, files } = fixture()
    const before = sdb.prepare('SELECT addon_list FROM account_canonical_addons').get().addon_list
    const out = await register({ ...io, watchlyUrl: 'https://watchly.example.com/nope/manifest.json', incomingRows: ROWS, chains: CHAINS })
    assert.equal(out.accountId, null)
    assert.equal(files.length, 0)
    assert.equal(sdb.prepare('SELECT addon_list FROM account_canonical_addons').get().addon_list, before)
})

test('a rollback file precedes the write and holds the previous ciphertext', async () => {
    const { sdb, io, files } = fixture()
    await register({ ...io, watchlyUrl: WATCHLY, incomingRows: ROWS, chains: CHAINS })
    assert.equal(files.length, 1)
    const saved = JSON.parse(fs.readFileSync(files[0], 'utf8'))
    assert.equal(saved.account_id, 'acct1')
    assert.equal(saved.rules.length, 2)
    assert.equal(JSON.parse(saved.canonical).length, 3, 'previous list preserved')
    void sdb
})

test('pause stops both rules writing, resume restores them', async () => {
    const { sdb, io } = fixture()
    assert.equal((await setPaused({ ...io, watchlyUrl: WATCHLY, paused: true, nowMs: 1 })).paused, true)
    assert.deepEqual(sdb.prepare('SELECT is_active FROM autopilot_rules ORDER BY id').all().map((r) => r.is_active), [0, 0])
    await setPaused({ ...io, watchlyUrl: WATCHLY, paused: false, nowMs: 2 })
    assert.deepEqual(sdb.prepare('SELECT is_active FROM autopilot_rules ORDER BY id').all().map((r) => r.is_active), [1, 1])
})

test('resolveAccount matches through trailing slash and manifest.json', () => {
    assert.equal(resolveAccount([{ account_id: 'acct1', plain: JSON.stringify(OLD) }], WATCHLY.replace('/manifest.json', '/')), 'acct1')
})

test('buildList carries an existing manifest forward for a known URL', () => {
    const existing = [{ transportUrl: SUBS, manifest: { id: 'org.stremio.opensubtitles' }, manifestId: 'org.stremio.opensubtitles', metadata: { lastUpdated: 'old' }, flags: { enabled: true } }]
    const list = buildList(existing, ROWS, CHAINS, 'now')
    const subs = list.find((a) => a.transportUrl === SUBS)
    assert.equal(subs.manifest.id, 'org.stremio.opensubtitles')
    assert.equal(subs.metadata.lastUpdated, 'old')
})
