// Spec 030 R5 / ticket T3 — give the seven legacy accounts their names back.
//
// The names only ever lived in the browser: `server_credentials.account_name` is null for every
// account created before the setup write path existed. The owner's 2026-11-01 export carries
// `accounts[].name` for all of them, so this maps id -> name and writes one column.
//
//   EXPORT=/path/to/AIOManager-Backup.json APPLY=1 node backfill-names.js
import fs from 'node:fs'
import Database from '/app/server/node_modules/better-sqlite3/lib/index.js'

const EXPORT = process.env.EXPORT
const APPLY = process.env.APPLY === '1'
if (!EXPORT) { console.error('EXPORT=<backup.json> is required'); process.exit(2) }

const state = JSON.parse(fs.readFileSync(EXPORT, 'utf8'))
const names = new Map()
for (const a of state.accounts || []) {
  if (a && typeof a.id === 'string' && typeof a.name === 'string' && a.name.trim()) {
    names.set(a.id, a.name.trim())
  }
}

const db = new Database('/app/data/aio.db')
const rows = db.prepare('SELECT account_id, account_name FROM server_credentials').all()
const plan = rows.filter((r) => !r.account_name && names.has(r.account_id))
  .map((r) => ({ account_id: r.account_id, name: names.get(r.account_id) }))

console.log(`export names: ${names.size} | credentials: ${rows.length} | to fill: ${plan.length}`)
for (const p of plan) console.log(`  ${p.account_id.slice(0, 8)} -> ${p.name}`)

if (!APPLY) { console.log('dry run — set APPLY=1 to write'); process.exit(0) }

const stmt = db.prepare('UPDATE server_credentials SET account_name = ?, updated_at = ? WHERE account_id = ? AND (account_name IS NULL OR account_name = ?)')
const now = Date.now()
let changed = 0
const tx = db.transaction(() => {
  for (const p of plan) changed += stmt.run(p.name, now, p.account_id, '').changes
})
tx()
console.log(`written: ${changed}`)
