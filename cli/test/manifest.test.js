const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');

const {
  buildManifest,
  serializeManifest,
  diffManifests,
  writeManifest,
  readManifestBytes,
  parseManifest,
  manifestPath,
  MANIFEST_DIR,
} = require('../lib/manifest');
const { isExcluded } = require('../lib/hash');

async function tmpDir() {
  return fs.promises.mkdtemp(path.join(os.tmpdir(), 'data-integrity-test-'));
}

async function writeFile(root, rel, content) {
  const full = path.join(root, rel);
  await fs.promises.mkdir(path.dirname(full), { recursive: true });
  await fs.promises.writeFile(full, content);
}

test('isExcluded matches directory names anywhere in the path', () => {
  assert.equal(isExcluded('.git', ['.git']), true);
  assert.equal(isExcluded('.git/objects/abc', ['.git']), true);
  assert.equal(isExcluded('sub/.git/HEAD', ['.git']), true);
  assert.equal(isExcluded('foo/bar.csv', ['.git']), false);
});

test('buildManifest hashes files deterministically and excludes .integrity', async () => {
  const root = await tmpDir();
  await writeFile(root, 'a.txt', 'hello\n');
  await writeFile(root, 'sub/b.txt', 'world\n');
  await writeFile(root, '.integrity/manifest.json', '{"should":"be ignored"}');

  const m1 = await buildManifest(root);
  const m2 = await buildManifest(root);

  assert.equal(m1.fileCount, 2);
  assert.equal(m1.totalBytes, 12);
  assert.deepEqual(
    m1.files.map((f) => f.path),
    ['a.txt', 'sub/b.txt'],
  );
  // 'hello\n' -> known SHA-256
  assert.equal(
    m1.files[0].sha256,
    '5891b5b522d5df086d0ff0b110fbd9d21bb4fc7163af34d08286a2e846f6be03',
  );
  // Two builds of an unchanged tree produce identical file lists (timestamps differ).
  assert.deepEqual(
    m1.files,
    m2.files,
  );
});

test('serializeManifest is stable: same object -> same bytes', () => {
  const manifest = {
    version: 1,
    algorithm: 'sha256',
    createdAt: '2026-05-19T00:00:00.000Z',
    fileCount: 1,
    totalBytes: 6,
    excludes: ['.integrity', '.git'],
    files: [{ path: 'a.txt', size: 6, sha256: 'deadbeef' }],
  };
  const b1 = serializeManifest(manifest);
  const b2 = serializeManifest(manifest);
  assert.equal(b1.toString('utf8'), b2.toString('utf8'));
  assert.ok(b1.toString('utf8').endsWith('\n'));
});

test('writeManifest + readManifestBytes round-trips byte-for-byte', async () => {
  const root = await tmpDir();
  await writeFile(root, 'a.txt', 'hello\n');
  const manifest = await buildManifest(root);
  const written = await writeManifest(root, manifest);
  const read = await readManifestBytes(root);
  assert.equal(written.toString('utf8'), read.toString('utf8'));
  const parsed = parseManifest(read);
  assert.deepEqual(parsed.files, manifest.files);
  assert.ok(fs.existsSync(manifestPath(root)));
  assert.ok(fs.existsSync(path.join(root, MANIFEST_DIR)));
});

test('diffManifests detects added, removed, and modified files', () => {
  const expected = {
    files: [
      { path: 'a.txt', sha256: 'aa', size: 1 },
      { path: 'b.txt', sha256: 'bb', size: 1 },
      { path: 'c.txt', sha256: 'cc', size: 1 },
    ],
  };
  const actual = {
    files: [
      { path: 'a.txt', sha256: 'aa', size: 1 }, // unchanged
      { path: 'b.txt', sha256: 'BB', size: 1 }, // modified
      // c.txt removed
      { path: 'd.txt', sha256: 'dd', size: 1 }, // added
    ],
  };
  const diffs = diffManifests(expected, actual);
  const kinds = diffs.reduce((acc, d) => {
    acc[d.kind] = (acc[d.kind] || []).concat(d.path);
    return acc;
  }, {});
  assert.deepEqual(kinds, {
    modified: ['b.txt'],
    removed: ['c.txt'],
    added: ['d.txt'],
  });
});

test('diffManifests on identical manifests returns no changes', () => {
  const m = { files: [{ path: 'a.txt', sha256: 'aa', size: 1 }] };
  assert.deepEqual(diffManifests(m, m), []);
});
