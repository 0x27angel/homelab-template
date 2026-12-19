// ADR 028 T4 — backfill (sync_user, sub, profile_index) -> account_id for accounts that predate
// the map. The profile index cannot be derived from the Nuvio JWT (it carries only `sub`), so the
// join uses each account's Watchly addon token against Watchly's own identity keys, which are
// piped in on stdin as `watchly:identity:nuvio:<sub>:<profile>=<token>`.
//
// Idempotent: INSERT OR IGNORE, and an account already mapped to another identity is reported,
// never overwritten. Dry run by default; pass APPLY=1 to write.
const crypto = require('crypto')
const Database = require('/app/server/node_modules/better-sqlite3')

const APPLY = process.env.APPLY === '1' || process.argv.includes('--apply')
const SYNC_USER = process.env.AIOM_SYNC_USER || '00000000-0000-4000-8000-000000000023'
const db = new Database('/app/data/aio.db')
const key = crypto.createHash('sha256').update(process.env.ENCRYPTION_KEY).digest()

function dec(data) {
    const p = String(data).split(':') // iv:ciphertext:authTag
    if (p.length !== 3) throw new Error('not a ciphertext')
    const d = crypto.createDecipheriv('aes-256-gcm', key, Buffer.from(p[0], 'base64'))
    d.setAuthTag(Buffer.from(p[2], 'base64'))
    return Buffer.concat([d.update(Buffer.from(p[1], 'base64')), d.final()]).toString()
}
const h = (s) => crypto.createHash('sha256').update(String(s)).digest('hex').slice(0, 10)
const tokenOf = (url) => {
    const m = String(url).match(/\/([A-Za-z0-9_-]{16,})\/manifest\.json/)
    return m ? h(m[1]) : null
}

db.exec(`CREATE TABLE IF NOT EXISTS account_profiles (
    account_id TEXT PRIMARY KEY, sync_user TEXT NOT NULL, sub TEXT NOT NULL,
    profile_index INTEGER NOT NULL, created_at INTEGER NOT NULL)`)
db.exec('CREATE UNIQUE INDEX IF NOT EXISTS ux_account_profiles_identity ON account_profiles (sync_user, sub, profile_index)')

const subs = new Map()
for (const r of db.prepare('select account_id, auth_key from server_credentials').all()) {
    try {
        const jwt = dec(r.auth_key)
        subs.set(r.account_id, JSON.parse(Buffer.from(jwt.split('.')[1], 'base64url').toString()).sub)
    } catch { subs.set(r.account_id, null) }
}

const accounts = []
for (const r of db.prepare('select account_id, addon_list from account_canonical_addons').all()) {
    let list = []
    try { list = JSON.parse(dec(r.addon_list) || '[]') } catch { /* empty */ }
    const w = list.find((e) => String((e && (e.transportUrl || e.url)) || '').includes('watchly'))
    accounts.push({ id: r.account_id, sub: subs.get(r.account_id) || null,
                    tok: tokenOf((w && (w.transportUrl || w.url)) || '') })
}

let buf = ''
process.stdin.on('data', (d) => { buf += d }).on('end', () => {
    const bySub = {}
    for (const line of buf.split('\n')) {
        const i = line.indexOf('=')
        if (i < 0) continue
        const m = line.slice(0, i).match(/nuvio:([^:]+):(\d+)\s*$/)
        if (!m) continue
        ;(bySub[m[1]] = bySub[m[1]] || []).push({ p: Number(m[2]), tok: h(line.slice(i + 1).trim()) })
    }

    const mapped = new Set(db.prepare('select account_id from account_profiles').all().map((r) => r.account_id))
    const taken = new Set(db.prepare("select sub || ':' || profile_index k from account_profiles").all().map((r) => r.k))
    const insert = db.prepare(`INSERT OR IGNORE INTO account_profiles
        (account_id, sync_user, sub, profile_index, created_at) VALUES (?,?,?,?,?)`)
    const report = { applied: 0, skipped: [], unmapped: [] }

    db.transaction(() => {
        for (const a of accounts) {
            if (mapped.has(a.id)) { report.skipped.push(`${a.id.slice(0, 8)} already mapped`); continue }
            const hit = a.sub && a.tok ? (bySub[a.sub] || []).find((c) => c.tok === a.tok) : null
            if (!hit) { report.unmapped.push(a.id.slice(0, 8)); continue }
            const identity = `${a.sub}:${hit.p}`
            if (taken.has(identity)) { report.skipped.push(`${a.id.slice(0, 8)} identity ${a.sub.slice(0, 8)}:${hit.p} already taken`); continue }
            if (APPLY) insert.run(a.id, SYNC_USER, a.sub, hit.p, Date.now())
            report.applied++
            console.log(`${APPLY ? 'mapped' : 'would map'} ${a.id.slice(0, 8)} -> sub ${a.sub.slice(0, 8)} profile ${hit.p}`)
        }
    })()

    if (report.unmapped.length) console.log(`unmapped (left alone): ${report.unmapped.join(', ')}`)
    for (const s of report.skipped) console.log(`skipped: ${s}`)
    console.log(`${APPLY ? 'applied' : 'dry run'}: ${report.applied}`)
    db.close()
})
