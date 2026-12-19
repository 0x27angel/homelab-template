// Canonical-chain registration for a Member's Setup (ADR 027).
//
// Pure-ish core: no Fastify, no app singletons. Everything it needs — a db handle with
// `query`/`run`, encrypt/decrypt, the key, the clock, a file writer — is injected, so the whole
// thing can be exercised against a temporary SQLite database.
//
// The invariant it protects: for one account, the canonical addon rows and BOTH rules carry the
// same account-wide list, each rule's chain is [primary, backup], and exactly the primary member of
// each chain is enabled. Writing only one of those places is what lets the autopilot revert a
// Member's own config.

import { applyOneActiveFlags } from '../autopilot/one-active.js'
import { normalizeAddonUrl } from '../utils/addon-url.js'

const URL_FIELDS = ['transportUrl', 'url']

function rowUrl(addon) {
    for (const field of URL_FIELDS) {
        const value = addon?.[field]
        if (typeof value === 'string' && value) return value
    }
    return ''
}

/**
 * Build the account-wide list from the Provisioner's ordered rows, carrying forward whatever the
 * stored row already knows (manifest, manifestId, lastUpdated) so a registration is not a rewrite
 * of 150 KB of manifests.
 */
export function buildList(existingList, incomingRows, chains, nowIso) {
    const existingByUrl = new Map()
    for (const addon of Array.isArray(existingList) ? existingList : []) {
        const key = normalizeAddonUrl(rowUrl(addon))
        if (key) existingByUrl.set(key, addon)
    }
    let list = (Array.isArray(incomingRows) ? incomingRows : []).map((row) => {
        const prev = existingByUrl.get(normalizeAddonUrl(row.url)) || null
        // Start from the stored entry and override only what a chain touches: the app keeps
        // flags and keys beyond `enabled`, and dropping them turns every registration into a
        // 150 KB rewrite that the syncer then pushes as a changed addon list.
        const metadata = { ...(prev?.metadata || {}) }
        // '' means "no custom name" (the client falls back to the manifest name); absent means
        // "leave whatever is stored". Both are distinct from a rename.
        if (typeof row.name === 'string') {
            if (row.name) metadata.customName = row.name
            else delete metadata.customName
        }
        if (!metadata.lastUpdated) metadata.lastUpdated = nowIso
        return {
            ...(prev || {}),
            transportUrl: row.url,
            manifestId: prev?.manifestId ?? null,
            metadata,
            manifest: prev?.manifest ?? null,
            flags: { ...(prev?.flags || {}), enabled: true },
        }
    })
    // Derive one-active flags per chain from the single account-wide list.
    for (const chain of Array.isArray(chains) ? chains : []) {
        if (!chain?.urls?.length || !chain.active) continue
        list = applyOneActiveFlags(list, chain.urls, chain.active).list
    }
    return list
}

/**
 * Find the account whose canonical Watchly row matches this manifest URL. The Watchly URL is the
 * only per-Member identifier that exists on both sides: no aiomanager table stores a Nuvio user id.
 */
export function resolveAccount(decryptedRows, watchlyUrl) {
    const want = normalizeAddonUrl(watchlyUrl)
    for (const row of decryptedRows) {
        let list
        try { list = JSON.parse(row.plain || '[]') } catch { continue }
        if (!Array.isArray(list)) continue
        if (list.some((a) => normalizeAddonUrl(rowUrl(a)) === want)) return row.account_id
    }
    return null
}

function fingerprintOf(list) {
    return JSON.stringify((Array.isArray(list) ? list : []).map((x) => [
        normalizeAddonUrl(rowUrl(x)),
        x?.flags?.enabled === true,
        x?.metadata?.customName ?? null,
    ]))
}

const sameList = (a, b) => fingerprintOf(a) === fingerprintOf(b)

async function loadAccount(db, decrypt, key, watchlyUrl, forcedAccountId = null) {
    const canonicalRows = await db.query('SELECT account_id, addon_list FROM account_canonical_addons')
    let accountId = null
    if (forcedAccountId) {
        accountId = canonicalRows.some((r) => r.account_id === forcedAccountId) ? forcedAccountId : null
    } else {
        const decrypted = canonicalRows.map((r) => ({ account_id: r.account_id, plain: decrypt(r.addon_list, key) }))
        accountId = resolveAccount(decrypted, watchlyUrl)
    }
    if (!accountId) return { accountId: null, canonical: null, rules: [] }
    const canonical = canonicalRows.find((r) => r.account_id === accountId)
    const rules = await db.query(
        'SELECT id, account_id, addon_list, priority_chain, active_url, is_active FROM autopilot_rules WHERE account_id = $1',
        [accountId])
    return { accountId, canonical, rules }
}

/**
 * Apply a registration. A rollback file with the previous ciphertext is written before anything is
 * touched, so restoring is a copy rather than a re-encryption. Identical state is a no-op.
 */
export async function register({ db, encrypt, decrypt, key, watchlyUrl, incomingRows, chains, backupDir, writeFile, nowMs, accountId: forcedAccountId = null }) {
    const { accountId, canonical, rules } = await loadAccount(db, decrypt, key, watchlyUrl, forcedAccountId)
    if (!accountId) return { changed: false, accountId: null, reason: 'no account carries that Watchly URL' }
    if (rules.length === 0) return { changed: false, accountId, reason: 'account has no rules' }

    const chain = (chains || []).find((c) => c?.urls?.length && c.active)
    if (!chain) return { changed: false, accountId, reason: 'no chain supplied' }

    const nowIso = new Date(nowMs).toISOString()
    const existingList = JSON.parse(decrypt(canonical.addon_list, key) || '[]')
    const list = buildList(existingList, incomingRows, chains, nowIso)
    const current = rules.map((r) => ({
        ...r,
        addon_list: JSON.parse(decrypt(r.addon_list, key) || '[]'),
        priority_chain: JSON.parse(decrypt(r.priority_chain, key) || '[]'),
        active_url: decrypt(r.active_url, key) || '',
    }))

    // A rule owns the chain it already carries: match its stored members against the supplied
    // chains so the metadata rule and the streams rule each get their own pair. A brand-new rule
    // falls back to the first chain.
    const targetFor = (rule) => {
        const stored = new Set((rule.priority_chain || []).map(normalizeAddonUrl))
        return chains.find((c) => c?.urls?.some((u) => stored.has(normalizeAddonUrl(u)))) || chain
    }

    const rulesChanged = current.some((r) => {
        const target = targetFor(r)
        return !sameList(r.addon_list, list)
            || JSON.stringify(r.priority_chain) !== JSON.stringify(target.urls)
            || normalizeAddonUrl(r.active_url) !== normalizeAddonUrl(target.active)
            || r.is_active !== 1
    })

    if (!rulesChanged && sameList(existingList, list)) {
        return { changed: false, accountId, rules: rules.length }
    }

    await writeFile(`${backupDir}/chain-${accountId}-${nowMs}.json`, JSON.stringify({
        account_id: accountId,
        at: nowIso,
        canonical: canonical.addon_list,
        rules: rules.map((r) => ({
            id: r.id, addon_list: r.addon_list, priority_chain: r.priority_chain,
            active_url: r.active_url, is_active: r.is_active,
        })),
    }))

    const encryptedList = encrypt(JSON.stringify(list), key)
    await db.run('UPDATE account_canonical_addons SET addon_list = $1, updated_at = $2 WHERE account_id = $3',
        [encryptedList, nowMs, accountId])
    for (const rule of current) {
        const target = targetFor(rule)
        await db.run('UPDATE autopilot_rules SET addon_list = $1, priority_chain = $2, active_url = $3, is_active = 1, updated_at = $4 WHERE id = $5',
            [encryptedList, encrypt(JSON.stringify(target.urls), key), encrypt(target.active, key), nowMs, rule.id])
    }
    return { changed: true, accountId, rules: current.length }
}

/** Pause or resume every rule for an account. A paused rule writes nothing, so nothing can revert. */
export async function setPaused({ db, decrypt, key, watchlyUrl, paused, nowMs }) {
    const { accountId, rules } = await loadAccount(db, decrypt, key, watchlyUrl)
    if (!accountId) return { changed: false, accountId: null, reason: 'no account carries that Watchly URL' }
    if (rules.length === 0) return { changed: false, accountId, reason: 'account has no rules' }
    await db.run('UPDATE autopilot_rules SET is_active = $1, updated_at = $2 WHERE account_id = $3',
        [paused ? 0 : 1, nowMs, accountId])
    return { changed: true, accountId, rules: rules.length, paused: Boolean(paused) }
}
