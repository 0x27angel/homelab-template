// ADR 028 T0: the internal-secret branch of verifyAuth, tested as a pure predicate.
// Runs inside the pinned image with the patched auth.js mounted:
//
//   docker run --rm --entrypoint /nodejs/bin/node --env INTERNAL_CHAIN_SECRET=s3cret \
//     -v "$PWD/auth.js:/app/server/auth.js:ro" -v "$PWD/auth-internal.test.js:/app/server/auth-internal.test.js:ro" \
//     "$IMAGE" --test /app/server/auth-internal.test.js
import test from 'node:test'
import assert from 'node:assert/strict'
import { internalSecretAuth } from '/app/server/auth.js'

const SECRET = process.env.INTERNAL_CHAIN_SECRET
const req = (headers) => ({ headers })

test('secret + user is accepted as that user', () => {
    assert.equal(internalSecretAuth(req({ 'x-internal-secret': SECRET, 'x-sync-user': '5467dbf2-x' })), '5467dbf2-x')
})

test('secret alone is not enough', () => {
    assert.equal(internalSecretAuth(req({ 'x-internal-secret': SECRET })), null)
})

test('user alone is not enough', () => {
    assert.equal(internalSecretAuth(req({ 'x-sync-user': '5467dbf2-x' })), null)
})

test('a wrong secret is rejected even with a user', () => {
    assert.equal(internalSecretAuth(req({ 'x-internal-secret': SECRET + 'x', 'x-sync-user': '5467dbf2-x' })), null)
})

test('an empty secret header is rejected', () => {
    assert.equal(internalSecretAuth(req({ 'x-internal-secret': '', 'x-sync-user': 'u' })), null)
})

test('no headers at all is rejected', () => {
    assert.equal(internalSecretAuth({}), null)
})
