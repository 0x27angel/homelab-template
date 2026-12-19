// ADR 028 / spec 028 T1 — resolve a Managed Account, creating it when AIOManager has never seen it.
//
// Creating goes through the app's OWN endpoint (`/api/autopilot/sync-batch`), never hand-written
// rows: `upsertRuleRecord` is a closure that also calls `scheduleRuleEnforcement`, so an INSERT here
// would produce a rule that does nothing until the next restart. The route passes `post`, which
// carries `x-internal-secret` + `x-sync-user` (patched `verifyAuth`, T0).
import { randomUUID } from 'node:crypto'
import { register } from './internal-chain-core.js'

const CREATE_TABLE = `CREATE TABLE IF NOT EXISTS account_profiles (
    account_id TEXT PRIMARY KEY,
    sync_user TEXT NOT NULL,
    sub TEXT NOT NULL,
    profile_index INTEGER NOT NULL,
    created_at INTEGER NOT NULL
)`
const CREATE_INDEX = `CREATE UNIQUE INDEX IF NOT EXISTS ux_account_profiles_identity
    ON account_profiles (sync_user, sub, profile_index)`

export async function ensureProfileTable(db) {
    await db.run(CREATE_TABLE)
    await db.run(CREATE_INDEX)
}

const resultsOf = (body) => {
    if (Array.isArray(body)) return body
    if (Array.isArray(body?.results)) return body.results
    return []
}

/**
 * Resolve in the ADR-ordered way: mapping by (sync_user, sub, profile_index) first, then the
 * Watchly URL, and only then create. `is_active: 0` on creation is deliberate — the chain write in
 * `register` is what turns the rules on, so a half-built account never enforces.
 */

/** The session bundle every healthy row holds; a bare token cannot be refreshed. */
function sessionValue({ authKey, refreshToken, expiresAt, profileId, baseUrl, publishableKey }) {
    if (!refreshToken) return authKey
    return JSON.stringify({
        accessToken: authKey,
        refreshToken,
        expiresAt: expiresAt == null ? null
            : (Number(expiresAt) < 1e12 ? Number(expiresAt) * 1000 : Number(expiresAt)),
        profileId: profileId ?? null,
        // Healthy rows carry null here; the app knows its own base URL.
        baseUrl: null,
        publishableKey: null,
    })
}

// The Nuvio session is NOT written here. AIOManager's own endpoints own it
// (POST /api/providers/nuvio/auth then POST /api/providers/connections/:id/credentials), which
// stores credential_type 'nuvio', row id 'nuvio:<account>:<connection>' and a refresh token.
// A row written by us was a foreign object: the app could not refresh it and the dashboard took
// it for a Stremio session.

export async function ensureAccount({
    db, decrypt, key, syncUser, sub, profileIndex, watchlyUrl,
    chains, addonList, authKey, post, encrypt, now = Date.now(), accountName = '',
    refreshToken = '', expiresAt = null, profileId = null, baseUrl = '', publishableKey = '',
}) {
    if (!syncUser || !sub || !Number.isInteger(profileIndex)) {
        return { accountId: null, created: false, reason: 'sync_user, sub and profile_index are required' }
    }

    const mapped = await db.query(
        'SELECT account_id FROM account_profiles WHERE sync_user = $1 AND sub = $2 AND profile_index = $3',
        [syncUser, String(sub), profileIndex])
    if (mapped.length) {
        const accountId = mapped[0].account_id
        const conn = await db.query(
            'SELECT connection_id FROM autopilot_rules WHERE account_id = $1 AND connection_id IS NOT NULL LIMIT 1',
            [accountId])
        const anyRule = await db.query('SELECT 1 AS x FROM autopilot_rules WHERE account_id = $1 LIMIT 1', [accountId])
        if (anyRule.length === 0) {
            // Deleting the account in the dashboard removes its rules but leaves the profile
            // mapping, so the next run takes this path and finds nothing to enforce — and no
            // connection id for the session. Rebuild the rules through the app's own batch API.
            const usable = (chains || []).filter((c) => c?.urls?.length && c.active)
            if (!usable.length) {
                return { accountId, connectionId: null, created: false,
                    reason: 'the account has no rules and no chain was supplied to rebuild them' }
            }
            const connectionId = randomUUID()
            const rebuilt = usable.map((c, i) => ({
                id: randomUUID(), accountId, connectionId, name: `chain-${i + 1}`,
                authKey, platform: 'nuvio', priorityChain: c.urls, activeUrl: c.active,
                addonList: Array.isArray(addonList) ? addonList : [], is_active: 0, is_automatic: 1,
            }))
            const body = await post('/api/autopilot/sync-batch', rebuilt)
            const results = resultsOf(body)
            if (results.length !== rebuilt.length || results.some((r) => !r?.ok)) {
                return { accountId, connectionId: null, created: false,
                    reason: `rule rebuild failed: ${JSON.stringify(body).slice(0, 160)}` }
            }
            await db.run(
                'INSERT OR IGNORE INTO account_canonical_addons (account_id, sync_user, updated_at) VALUES ($1, $2, $3)',
                [accountId, syncUser, now])
            return { accountId, connectionId, created: false, recreated: true, reason: 'rules rebuilt' }
        }
        // The session handover needs this id on every path, not only on creation: it is the key
        // AIOManager stores the credential under.
        return { accountId, connectionId: conn[0]?.connection_id || null, created: false, reason: 'mapped' }
    }

    // A row already carrying this Watchly URL is the same account seen before the map existed.
    const canonicalRows = await db.query('SELECT account_id, addon_list FROM account_canonical_addons')
    const byUrl = canonicalRows.find((r) => {
        const list = JSON.parse(decrypt(r.addon_list, key) || '[]')
        return Array.isArray(list) && list.some((a) => {
            const url = typeof a === 'string' ? a : (a?.transportUrl || a?.url || '')
            const strip = (u) => String(u).split('?')[0].replace(/\/+$/, '')
            return url && strip(url) === strip(watchlyUrl)
        })
    })
    if (byUrl) {
        const clash = await db.query('SELECT sub, profile_index FROM account_profiles WHERE account_id = $1', [byUrl.account_id])
        if (clash.length && (String(clash[0].sub) !== String(sub) || Number(clash[0].profile_index) !== profileIndex)) {
            return { accountId: null, created: false, reason: 'account is already mapped to another profile' }
        }
        await db.run(
            'INSERT OR IGNORE INTO account_profiles (account_id, sync_user, sub, profile_index, created_at) VALUES ($1, $2, $3, $4, $5)',
            [byUrl.account_id, syncUser, String(sub), profileIndex, now])
        {
            const found = await db.query(
                'SELECT connection_id FROM autopilot_rules WHERE account_id = $1 AND connection_id IS NOT NULL LIMIT 1',
                [byUrl.account_id])
            return { accountId: byUrl.account_id, connectionId: found[0]?.connection_id || null,
                created: false, reason: 'watchly' }
        }
    }

    if (!authKey) return { accountId: null, created: false, reason: 'a Nuvio auth key is required to create an account' }
    const usable = (chains || []).filter((c) => c?.urls?.length && c.active)
    if (!usable.length) return { accountId: null, created: false, reason: 'a chain is required to create an account' }

    const accountId = randomUUID()
    const connectionId = randomUUID()
    const rules = usable.map((c, i) => ({
        id: randomUUID(),
        accountId,
        connectionId,
        name: `chain-${i + 1}`,
        authKey,
        platform: 'nuvio',
        priorityChain: c.urls,
        activeUrl: c.active,
        addonList: Array.isArray(addonList) ? addonList : [],
        is_active: 0,
        is_automatic: 1,
    }))

    const body = await post('/api/autopilot/sync-batch', rules)
    const results = resultsOf(body)
    const failed = results.filter((r) => !r?.ok).length
    if (results.length !== rules.length || failed > 0) {
        return {
            accountId: null, created: false, accountIdDangling: failed > 0 ? accountId : null,
            reason: `rule creation failed: ${JSON.stringify(body).slice(0, 180)}`,
        }
    }

    await db.run(
        'INSERT OR IGNORE INTO account_canonical_addons (account_id, sync_user, updated_at) VALUES ($1, $2, $3)',
        [accountId, syncUser, now])
    await db.run(
        'INSERT OR IGNORE INTO account_profiles (account_id, sync_user, sub, profile_index, created_at) VALUES ($1, $2, $3, $4, $5)',
        [accountId, syncUser, String(sub), profileIndex, now])

    // server_credentials is what makes the account visible (and enforceable); without it the row
    // exists only in the canonical table, and AIOManager's account list never shows it.
    // Written here rather than through /api/credentials/sync: that endpoint PRUNES every
    // credential missing from `allAccountIds` (or, when absent, from the payload), so one narrow
    // call would delete the other members. A single INSERT cannot.
    return { accountId, connectionId, created: true, reason: 'created' }
}

/** ensure + register in one call: the rules exist (inactive) only if the chain write then lands. */
export async function ensureAndRegister({ db, encrypt, decrypt, key, backupDir, writeFile, nowMs, payload, post }) {
    const ensured = await ensureAccount({ db, decrypt, encrypt, key, post, now: nowMs, ...payload })
    if (!ensured.accountId) return { ...ensured, changed: false }
    const written = await register({
        db, encrypt, decrypt, key, watchlyUrl: payload.watchlyUrl,
        incomingRows: payload.rows, chains: payload.chains,
        backupDir, writeFile, nowMs, accountId: ensured.accountId,
    })
    return { ...ensured, ...written, created: ensured.created }
}
