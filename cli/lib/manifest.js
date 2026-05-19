const fs = require('fs');
const path = require('path');
const { hashFile, walkFiles } = require('./hash');

const MANIFEST_DIR = '.integrity';
const MANIFEST_FILE = 'manifest.json';
const OTS_FILE = 'manifest.json.ots';
const MANIFEST_VERSION = 1;
const DEFAULT_EXCLUDES = [MANIFEST_DIR, '.git'];

function manifestPath(root) {
  return path.join(root, MANIFEST_DIR, MANIFEST_FILE);
}

function otsPath(root) {
  return path.join(root, MANIFEST_DIR, OTS_FILE);
}

async function buildManifest(root, { extraExcludes = [] } = {}) {
  const excludes = [...DEFAULT_EXCLUDES, ...extraExcludes];
  const files = [];
  for await (const { full, rel } of walkFiles(root, excludes)) {
    const stat = await fs.promises.stat(full);
    const sha256 = await hashFile(full);
    files.push({
      path: rel.split(path.sep).join('/'),
      size: stat.size,
      sha256,
    });
  }
  files.sort((a, b) => a.path.localeCompare(b.path));
  const totalBytes = files.reduce((s, f) => s + f.size, 0);
  return {
    version: MANIFEST_VERSION,
    algorithm: 'sha256',
    createdAt: new Date().toISOString(),
    fileCount: files.length,
    totalBytes,
    excludes,
    files,
  };
}

// Serialize a manifest object to the exact bytes that will be written to disk
// and bound to the OpenTimestamps proof. Keep this stable — changing the
// formatting would invalidate every previously-issued proof.
function serializeManifest(manifest) {
  return Buffer.from(JSON.stringify(manifest, null, 2) + '\n', 'utf8');
}

async function writeManifest(root, manifest) {
  const dir = path.join(root, MANIFEST_DIR);
  await fs.promises.mkdir(dir, { recursive: true });
  const bytes = serializeManifest(manifest);
  await fs.promises.writeFile(manifestPath(root), bytes);
  return bytes;
}

async function readManifestBytes(root) {
  return fs.promises.readFile(manifestPath(root));
}

function parseManifest(bytes) {
  return JSON.parse(bytes.toString('utf8'));
}

function diffManifests(expected, actual) {
  const changes = [];
  const a = new Map(expected.files.map((f) => [f.path, f]));
  const b = new Map(actual.files.map((f) => [f.path, f]));
  for (const [p, fa] of a) {
    const fb = b.get(p);
    if (!fb) {
      changes.push({ kind: 'removed', path: p });
    } else if (fb.sha256 !== fa.sha256) {
      changes.push({ kind: 'modified', path: p, expected: fa.sha256, actual: fb.sha256 });
    }
  }
  for (const [p] of b) {
    if (!a.has(p)) changes.push({ kind: 'added', path: p });
  }
  return changes;
}

module.exports = {
  MANIFEST_DIR,
  MANIFEST_FILE,
  OTS_FILE,
  MANIFEST_VERSION,
  DEFAULT_EXCLUDES,
  manifestPath,
  otsPath,
  buildManifest,
  serializeManifest,
  writeManifest,
  readManifestBytes,
  parseManifest,
  diffManifests,
};
