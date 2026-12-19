'use strict';
/**
 * Copies the current TURN credential from the credential service into Haven's
 * server_settings, which is what Haven's /api/ice-servers serves to clients.
 *
 * Runs INSIDE the Haven container (it owns the DB and better-sqlite3):
 *   docker exec haven node /data/turn-sync.js
 *
 * Haven reads those six ICE keys per request, so no restart is needed.
 * The old credential is left in place until it expires; only the current one
 * is written, so a client that fetched a minute ago keeps working.
 */
const Database = require('/app/node_modules/better-sqlite3');

const SERVICE = process.env.TURN_SERVICE_URL || 'http://turn-credentials:8080';
const DB_PATH = process.env.HAVEN_DB || '/data/haven.db';

/* Haven emits exactly one TURN URL and caps the ICE list at 4 entries, so pick
 * the most firewall-proof one: TLS on 443 survives UDP blocking and hotel /
 * corporate networks, which is the whole reason this service exists. */
function pickTurn(list) {
  const turn = list.filter((e) => /^turns?:/i.test(String(e.urls || '')));
  const byPreference = [
    turn.find((e) => /^turns:/i.test(e.urls)),
    turn.find((e) => /^turn:.*transport=tcp/i.test(e.urls)),
    turn.find((e) => /^turn:/i.test(e.urls)),
  ].filter(Boolean);
  return byPreference[0] || null;
}

(async () => {
  const res = await fetch(`${SERVICE}/ice-servers`, { signal: AbortSignal.timeout(10000) });
  if (!res.ok) throw new Error(`credential service -> ${res.status}`);
  const { iceServers } = await res.json();
  const turn = pickTurn(iceServers || []);
  if (!turn) throw new Error('no TURN entry in the ICE server array');

  const db = new Database(DB_PATH);
  const upsert = db.prepare(
    'INSERT INTO server_settings (key, value) VALUES (?, ?) ' +
    'ON CONFLICT(key) DO UPDATE SET value = excluded.value');
  const write = db.transaction((rows) => { for (const [k, v] of rows) upsert.run(k, v); });
  write([
    ['turn_url', String(turn.urls)],
    ['turn_username', String(turn.username || '')],
    ['turn_password', String(turn.credential || '')],
  ]);

  const row = db.prepare("select value from server_settings where key = 'turn_url'").get();
  console.log(`[turn-sync] haven turn_url = ${row.value}`);
  db.close();
})().catch((err) => {
  console.error('[turn-sync] failed:', err.message);
  process.exit(1);
});
