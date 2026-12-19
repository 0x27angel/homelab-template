// Fidelity guard for buildList: a registration must not flatten a stored addon entry.
// The live table stores {transportUrl, manifestId, metadata, manifest, flags} — anything the
// rebuild drops is pushed to every client as a changed addon list.
import test from 'node:test'
import assert from 'node:assert/strict'
import { buildList } from '/app/server/routes/internal-chain-core.js'

const U = 'https://aiometadata.example.com/stremio/aaaa/pw/manifest.json'
const STORED = [{
    transportUrl: U,
    manifestId: 'm1',
    metadata: { customName: 'AIOMetadata', lastUpdated: 111, posterShape: 'poster' },
    manifest: { id: 'x', version: '1.0.0' },
    flags: { enabled: true, pinned: true },
    someFutureKey: 'keep-me',
}]

test('stored entry survives a re-registration intact', () => {
    const [entry] = buildList(STORED, [{ name: 'AIOMetadata', url: U }], [], 'now')
    assert.equal(entry.manifestId, 'm1')
    assert.deepEqual(entry.manifest, { id: 'x', version: '1.0.0' })
    assert.equal(entry.metadata.posterShape, 'poster')
    assert.equal(entry.metadata.lastUpdated, 111)
    assert.equal(entry.flags.pinned, true)
    assert.equal(entry.someFutureKey, 'keep-me')
    assert.deepEqual(entry, STORED[0], 'unchanged input must produce an identical entry')
})

test('a new url gets the same shape, with enabled set', () => {
    const [entry] = buildList(STORED, [{ name: 'Watchly', url: 'https://watchly.example.com/t/manifest.json' }], [], 'now')
    assert.equal(entry.transportUrl, 'https://watchly.example.com/t/manifest.json')
    assert.equal(entry.manifestId, null)
    assert.equal(entry.flags.enabled, true)
    assert.equal(entry.metadata.customName, 'Watchly')
})
