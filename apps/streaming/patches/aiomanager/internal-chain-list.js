// ADR 029 / spec 029 T0 — the read model behind the admin page.
//
// One row per Managed Account: identity (sub/profile), display name, both rules with their
// own chains, the canonical addon count, and computed drift. No secret is ever returned —
// auth keys, api keys, secrets and tokens stay in the database.
export async function listAccounts({ db, decrypt, key }) {
    const [canonRows, profs, creds, rules, stats] = await Promise.all([
        db.query('select account_id, addon_list, updated_at from account_canonical_addons'),
        db.query('select account_id, sub, profile_index from account_profiles'),
        db.query('select account_id, account_name from server_credentials'),
        db.query('select id, account_id, name, is_active, priority_chain, active_url, updated_at from autopilot_rules'),
        db.query('select account_id, max(updated_at) as last_at from autopilot_rule_stats group by account_id').catch(() => []),
    ])

    const profBy = new Map(profs.map((p) => [p.account_id, p]))
    const credBy = new Map(creds.map((c) => [c.account_id, c]))
    const statBy = new Map((stats || []).map((s) => [s.account_id, s.last_at]))
    const rulesBy = new Map()
    for (const rule of rules) {
        const list = rulesBy.get(rule.account_id) || []
        list.push(rule)
        rulesBy.set(rule.account_id, list)
    }

    const accounts = canonRows.map((row) => {
        const accountRules = (rulesBy.get(row.account_id) || []).map((rule) => {
            let chain = []
            try { chain = JSON.parse(decrypt(rule.priority_chain, key) || '[]') } catch { chain = null }
            return {
                id: rule.id,
                name: rule.name,
                is_active: Number(rule.is_active) === 1,
                // active_url is stored encrypted on some rows and plain on older ones.
                active_url: maybeUrl(rule.active_url, decrypt, key),
                chain: chain === null ? null : chain.filter((u) => typeof u === 'string' && /^https?:\/\//.test(u)),
                updated_at: rule.updated_at || null,
            }
        })

        let addons = null
        try {
            const parsed = JSON.parse(decrypt(row.addon_list, key) || '[]')
            addons = Array.isArray(parsed) ? parsed : null
        } catch { addons = null }

        const profile = profBy.get(row.account_id) || null
        const urls = (addons || []).map((a) => String((a && (a.transportUrl || a.url)) || ''))
        const chainUrls = new Set(accountRules.flatMap((r) => r.chain || []))

        return {
            account_id: row.account_id,
            sub: profile ? profile.sub : null,
            profile_index: profile ? Number(profile.profile_index) : null,
            account_name: (credBy.get(row.account_id) || {}).account_name || '',
            addon_count: addons ? addons.length : null,
            updated_at: row.updated_at || null,
            last_enforced_at: statBy.get(row.account_id) || null,
            rules: accountRules,
            drift: driftOf({ addons, urls, chainUrls, rules: accountRules }),
        }
    })

    return {
        accounts: accounts.sort((a, b) => String(a.account_id).localeCompare(String(b.account_id))),
        generated_at: Date.now(),
    }
}

function maybeUrl(value, decrypt, key) {
    if (!value) return null
    try {
        const plain = decrypt(value, key)
        if (typeof plain === 'string' && /^https?:\/\//.test(plain)) return plain
    } catch { /* not ciphertext */ }
    return String(value)
}

/** A one-line reason, or null when the account looks exactly as registration left it. */
function driftOf({ addons, urls, chainUrls, rules }) {
    if (addons === null) return 'unreadable'
    if (rules.length === 0) return 'no rules'
    const active = rules.filter((r) => r.is_active)
    if (active.length === 0) return 'paused'
    if (rules.some((r) => r.chain === null)) return 'unreadable chain'

    const bothChains = rules.map((r) => (r.chain || []).join('|'))
    if (rules.length > 1 && new Set(bothChains).size === 1) return 'both rules on one chain'

    for (const rule of rules) {
        if (rule.active_url && !(rule.chain || []).includes(rule.active_url)) return 'active url off chain'
    }
    // Only a URL that could belong to a chain counts: same host as a chain member but absent
    // from every chain. Watchly and OpenSubtitles live outside the pairs by design.
    const chainHosts = new Set([...chainUrls].map((u) => { try { return new URL(u).host } catch { return '' } }))
    const stray = urls.find((u) => {
        if (!u || chainUrls.has(u)) return false
        try { return chainHosts.has(new URL(u).host) } catch { return false }
    })
    if (stray) return 'addon outside every chain'
    if (!urls.some((u) => u.includes('watchly'))) return 'watchly missing'
    return null
}
