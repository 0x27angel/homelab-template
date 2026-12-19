// Internal registration endpoint (ADR 027). The Provisioner is the only caller.
//
// Deliberately inert until INTERNAL_CHAIN_SECRET is set: with no secret the route answers 503, so
// shipping the mount cannot open a write path by itself. The secret lives in sops and is shared by
// the `setup` and `aiomanager` containers.
//
// This route is the ONLY writer outside the app's own routes. It exists because the alternative —
// a second process opening aio.db — would need the app's encryption key in another container and
// would put two writers on one SQLite file.

import fs from 'fs/promises'
import crypto from 'crypto'
import db from '../db.js'
import { decrypt, encrypt } from '../crypto.js'
import { PRIMARY_KEY, FALLBACK_KEYS } from '../keys.js'
import { writeCloudState, readCloudState } from './internal-chain-blob.js'
import { register, setPaused } from './internal-chain-core.js'
import { ensureAndRegister, ensureProfileTable } from './internal-chain-account.js'
import { listAccounts } from './internal-chain-list.js'

const BACKUP_DIR = process.env.INTERNAL_CHAIN_BACKUP_DIR || '/app/data/backups'

function secretOk(provided, expected) {
    if (!expected) return false
    const a = Buffer.from(String(provided || ''))
    const b = Buffer.from(String(expected))
    return a.length === b.length && crypto.timingSafeEqual(a, b)
}

function validRows(rows) {
    // `name` is optional: '' means "no custom name", absent means "leave as stored".
    return Array.isArray(rows) && rows.length > 0 && rows.every((r) =>
        r && typeof r.url === 'string' && /^https?:\/\//.test(r.url)
        && (r.name === undefined || typeof r.name === 'string'))
}

function validChains(chains) {
    return Array.isArray(chains) && chains.length > 0 && chains.every((c) =>
        c && Array.isArray(c.urls) && c.urls.length >= 1 && typeof c.active === 'string' && c.active)
}

// ADR 027 (2.1.0): the app answers this path from the onRequest hook in auth.js. Upstream main.js
// owns the Fastify instance and has already called listen() by the time a hook first runs, so a
// late fastify.route() is refused (FST_ERR_INSTANCE_ALREADY_LISTENING). This factory is shared by
// that hook and by the plain registration below, so both run the exact same handler.
export function createInternalChainHandler(fastify) {
    // ADR 028: the (sync_user, sub, profile_index) -> account_id map lives beside the app's tables,
    // created here so a fresh DB never needs a migration step.
    ensureProfileTable(db).catch((err) =>
        fastify.log.warn({ category: 'Registration' }, `account_profiles init failed: ${err?.message || err}`))
    return async function internalChainHandler(request, reply) {
        const expected = process.env.INTERNAL_CHAIN_SECRET
        if (!expected) return reply.code(503).send({ ok: false, error: 'registration is not enabled' })
        if (!secretOk(request.headers['x-internal-secret'], expected)) {
            return reply.code(401).send({ ok: false, error: 'unauthorized' })
        }

        const body = request.body || {}
        const action = body.action || 'register'
        // The read model needs no per-account input, so it is answered before the write
        // validation below (which requires watchly_url).
        if (action === 'list') {
            return { ok: true, ...(await listAccounts({ db, decrypt, key: PRIMARY_KEY })) }
        }

        // Spec 030 R2 — the last step of onboarding: put the account where the dashboard reads
        // it. Best effort: no tenant key or a duplicate identity skips, it never fails the run.

        if (action === 'sync-state') {
            const out = await writeCloudState({
                db,
                decryptAtRest: (v) => decrypt(v, FALLBACK_KEYS),
                // encrypt() takes ONE key. Handing it the array coerces to "key1,key2" and writes
                // a row nothing can decrypt — it only looks harmless while FALLBACK_KEYS has one
                // element (String(['k']) === 'k'). This box has two (env + data/server_secret.key),
                // so the first non-skipped cloud-state write corrupted the tenant row.
                encryptAtRest: (v) => encrypt(v, FALLBACK_KEYS[0]),
                tenantKey: process.env.AIOM_SYNC_KEY || '',
                syncUser: body.sync_user,
                payload: body,
            })
            return { ok: true, ...out }
        }

        // Spec 032 T4: prove the account is in the list the dashboard renders, by reading the same
        // row the dashboard reads. A write that returned ok is not evidence; this is.
        if (action === 'verify-visible') {
            const out = await readCloudState({
                db,
                decryptAtRest: (v) => decrypt(v, FALLBACK_KEYS),
                tenantKey: process.env.AIOM_SYNC_KEY || '',
                syncUser: body.sync_user,
            })
            // Server truth is the row the enforcement loop reads. The client blob is a second
            // opinion we may not be able to take: a tenant whose row carries no `data` envelope
            // (never pushed from the browser) is legal and leaves readCloudState unreadable, while
            // the account is registered and enforcing. Report both so a caller can score the one
            // it actually means instead of turning "cannot read the blob" into "not visible".
            let serverPresent = false
            try {
                const row = await db.get(
                    'SELECT 1 AS x FROM account_canonical_addons WHERE account_id = $1 AND sync_user = $2 LIMIT 1',
                    [String(body.account_id), String(body.sync_user)])
                serverPresent = !!row
            } catch { /* absence of the table is not presence of the account */ }
            if (out.skipped) {
                return { ok: true, present: false, server_present: serverPresent, skipped: out.skipped }
            }
            const present = out.accounts.some((a) => String(a.id) === String(body.account_id))
            return { ok: true, present, server_present: serverPresent, accounts: out.accounts.length }
        }

        if (action === 'session-live') {
            // Spec 032 T5: a stored token proves nothing. Refresh through the same refresher the
            // reconciler uses and report liveness by whether a token came back.
            const { account_id, connection_id } = body
            if (!account_id || !connection_id) {
                return reply.code(400).send({ error: 'account_id and connection_id are required' })
            }
            const { refreshNuvioToken } = await import('../providers/token-refresh.js')
            try {
                // 2.1.0: refreshNuvioToken gained a syncUser argument (cache-key scope).
                const fresh = await refreshNuvioToken(connection_id, account_id, String(request.headers['x-sync-user'] || body.sync_user || ''))
                // refreshNuvioToken returns the existing bundle unchanged when the token is not near
                // expiry ("not-expiring"), so a returned access token means the session is usable —
                // it does not mean a rotation happened.
                const token = fresh && (fresh.accessToken || fresh.access_token || fresh.authKey || fresh.auth_key)
                if (!token) return { ok: true, live: false, error: 'no token returned' }
                return { ok: true, live: true, token_length: String(token).length, expires_at: fresh.expiresAt || fresh.expires_at || null }
            } catch (err) {
                return { ok: true, live: false, error: err.message }
            }
        }

        const nowMs = Date.now()
        try {
            // Pausing from the admin page names the account directly; the setup form still
            // names the Watchly URL. Both end in the same rule flip.
            if ((action === 'pause' || action === 'resume') && typeof body.account_id === 'string' && body.account_id) {
                const res = await db.run(
                    'UPDATE autopilot_rules SET is_active = $1, updated_at = $2 WHERE account_id = $3',
                    [action === 'pause' ? 0 : 1, nowMs, body.account_id])
                return { ok: true, accountId: body.account_id, paused: action === 'pause', changed: res.changes > 0 }
            }

            const watchlyUrl = body.watchly_url
            if (typeof watchlyUrl !== 'string' || !/^https?:\/\//.test(watchlyUrl)) {
                return reply.code(400).send({ ok: false, error: 'watchly_url is required' })
            }

            if (action === 'pause' || action === 'resume') {
                const out = await setPaused({
                    db, decrypt, key: PRIMARY_KEY, watchlyUrl,
                    paused: action === 'pause', nowMs,
                })
                if (!out.accountId) return reply.code(409).send({ ok: false, ...out })
                return { ok: true, ...out }
            }

            if (action === 'ensure') {
                if (!validRows(body.rows)) return reply.code(400).send({ ok: false, error: 'rows are required' })
                if (!validChains(body.chains)) return reply.code(400).send({ ok: false, error: 'chains are required' })
                const syncUser = String(body.sync_user || '')
                const sub = String(body.sub || '')
                const profileIndex = Number.isInteger(body.profile_index) ? body.profile_index : -1
                if (!syncUser || !sub || profileIndex < 0) {
                    return reply.code(400).send({ ok: false, error: 'sync_user, sub and profile_index are required' })
                }
                const port = process.env.PORT || '1610'
                // The app's own endpoint, authenticated by the T0 branch of verifyAuth.
                const post = async (path, payload) => {
                    const res = await fetch(`http://127.0.0.1:${port}${path}`, {
                        method: 'POST',
                        headers: {
                            'content-type': 'application/json',
                            'x-internal-secret': process.env.INTERNAL_CHAIN_SECRET || '',
                            'x-sync-user': syncUser,
                        },
                        body: JSON.stringify(payload),
                    })
                    return res.json().catch(() => ({}))
                }
                const out = await ensureAndRegister({
                    db, encrypt, decrypt, key: PRIMARY_KEY, backupDir: BACKUP_DIR,
                    writeFile: fs.writeFile, nowMs, post,
                    payload: {
                        syncUser, sub, profileIndex,
                        watchlyUrl, chains: body.chains, rows: body.rows,
                        addonList: Array.isArray(body.addon_list) ? body.addon_list : [],
                        authKey: typeof body.nuvio_auth_key === 'string' ? body.nuvio_auth_key : '',
                        // The session bundle: a bare token cannot be refreshed, and an
                        // unrefreshable row is reported as an expired session.
                        refreshToken: typeof body.nuvio_refresh_token === 'string' ? body.nuvio_refresh_token : '',
                        expiresAt: body.nuvio_expires_at ?? null,
                        profileId: typeof body.nuvio_profile_id === 'string' ? body.nuvio_profile_id : null,
                        baseUrl: typeof body.nuvio_base_url === 'string' ? body.nuvio_base_url : '',
                        publishableKey: typeof body.nuvio_publishable_key === 'string' ? body.nuvio_publishable_key : '',
                        accountName: typeof body.account_name === 'string' ? body.account_name : '',
                    },
                })
                if (!out.accountId) {
                    const code = /required/.test(String(out.reason)) ? 400 : 409
                    return reply.code(code).send({ ok: false, ...out })
                }
                return { ok: true, ...out }
            }

            if (!validRows(body.rows)) return reply.code(400).send({ ok: false, error: 'rows are required' })
            if (!validChains(body.chains)) return reply.code(400).send({ ok: false, error: 'chains are required' })

            const out = await register({
                db, encrypt, decrypt, key: PRIMARY_KEY, watchlyUrl,
                incomingRows: body.rows, chains: body.chains,
                backupDir: BACKUP_DIR, writeFile: fs.writeFile, nowMs,
            })
            if (!out.accountId) return reply.code(409).send({ ok: false, ...out })
            return { ok: true, ...out }
        } catch (err) {
            request.log.error({ category: 'Registration' }, `chain registration failed: ${err?.message || err}`)
            return reply.code(500).send({ ok: false, error: 'registration failed' })
        }
    }
}

// Kept for callers that can register before listen (tests, or a future upstream seam).
export function registerInternalChainRoutes(fastify) {
    fastify.post('/api/internal/account-chain', createInternalChainHandler(fastify))
}
