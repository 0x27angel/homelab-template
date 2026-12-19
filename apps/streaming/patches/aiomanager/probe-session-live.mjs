// Tight loop for the "session broken / sync not working" symptom.
// Green = the app can obtain a live Nuvio token for the account.
// Red   = refreshNuvioToken returns null (no nuvio credential it can find) or throws.
import db from '/app/server/db.js'

const ACC = '00000000-0000-4000-8000-000000000015'
await db.init()
// Taken from the row itself: a hardcoded id goes stale the moment registration mints a new
// connection, and then the probe reports RED for the wrong reason.
const CONN = (await db.query(
  "SELECT connection_id FROM server_credentials WHERE account_id = $1 AND credential_type = 'nuvio' LIMIT 1",
  [ACC]))[0]?.connection_id
const { refreshNuvioToken } = await import('/app/server/providers/token-refresh.js')

const rows = await db.query(
  'SELECT credential_type, connection_id FROM server_credentials WHERE account_id = $1', [ACC])
console.log('credential rows:', JSON.stringify(rows))

try {
  const bundle = await refreshNuvioToken(CONN, ACC)
  if (!bundle?.accessToken) {
    console.log('RESULT: RED — no usable session (refreshNuvioToken returned null)')
    process.exitCode = 1
  } else {
    console.log('RESULT: GREEN — session live, token len', bundle.accessToken.length,
      '| expiresAt', new Date(bundle.expiresAt).toISOString())
  }
} catch (err) {
  console.log('RESULT: RED — refresh threw:', err.message)
  process.exitCode = 1
}
process.exit(process.exitCode ?? 0)
