// Run the AIOManager patch tests inside an ephemeral container built from the pinned image.
//
// Why this shape:
//   * the tests import absolute /app/server paths and better-sqlite3, so they only resolve inside
//     the image (on the host they fail with ERR_MODULE_NOT_FOUND);
//   * the running `aiomanager` container does not carry the .test.js files, so `docker exec` could
//     never run them either;
//   * the image ships this repo's patched files only as bind mounts, so a naive run would test the
//     image's stock copies. This runner maps every mounted patch onto its real path first.
//
// Usage (from run-tests.sh): node /runner.mjs   with the patch dir mounted at /tests (read-only).
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'

const TESTS = '/tests'
const SERVER = '/app/server'

// 1. Map every mounted patch onto the path the app (and the tests) import it from.
const byName = new Map()
function walk(dir, depth = 0) {
  if (depth > 4) return
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === 'node_modules') continue
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) walk(full, depth + 1)
    else if (entry.name.endsWith('.js')) byName.set(entry.name, full)
  }
}
walk(SERVER)

let mapped = 0
for (const file of fs.readdirSync(TESTS)) {
  if (!file.endsWith('.js') || file.endsWith('.test.js') || file === 'run-node-tests.mjs') continue
  // The patch dir contains a *directory* named lib-stremio-credentials.js (scratch, not code);
  // copyFileSync on it raises EISDIR, so only real files are patches.
  if (!fs.statSync(path.join(TESTS, file)).isFile()) continue
  // A patch either replaces an image file (same basename) or is a new module the app imports from a
  // route path (internal-chain*.js, sync-blob.js). The image has no copy of the latter, so they land
  // in routes/ where the tests and the mounted server code import them from.
  const target = byName.get(file) || path.join(SERVER, 'routes', file)
  try {
    if (fs.existsSync(target) && fs.statSync(target).isDirectory()) continue
    fs.copyFileSync(path.join(TESTS, file), target)
    mapped += 1
  } catch (err) {
    console.log(`WARN could not map ${file}: ${err.message}`)
  }
}
console.log(`mapped ${mapped} patched file(s) onto ${SERVER}`)

// 2. Run each test file; collect results so one failure does not hide the others.
const tests = fs.readdirSync(TESTS).filter((f) => f.endsWith('.test.js')).sort()
if (!tests.length) {
  console.error(`no *.test.js under ${TESTS}`)
  process.exit(2)
}

let failed = 0
// Tests that read INTERNAL_CHAIN_SECRET only need a value both sides agree on; the predicate
// compares header against env, so a fixed test value is correct and keeps the real secret out.
const childEnv = { ...process.env, INTERNAL_CHAIN_SECRET: process.env.INTERNAL_CHAIN_SECRET || 'test-internal-secret' }
for (const file of tests) {
  const run = spawnSync(process.execPath, ['--test', path.join(TESTS, file)], { encoding: 'utf8', env: childEnv })
  const out = `${run.stdout || ''}${run.stderr || ''}`
  const pass = /# pass (\d+)/.exec(out)?.[1]
  const fail = /# fail (\d+)/.exec(out)?.[1]
  const ok = run.status === 0
  if (!ok) failed += 1
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${file.padEnd(34)} pass=${pass ?? '?'} fail=${fail ?? '?'}`)
  if (!ok) console.log(out.split('\n').filter((l) => /Error|not ok|expected|actual/.test(l)).slice(0, 12).join('\n'))
}
console.log(`\n${tests.length - failed}/${tests.length} test files green`)
process.exit(failed ? 1 : 0)
