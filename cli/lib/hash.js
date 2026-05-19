const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

function hashFile(filePath) {
  return new Promise((resolve, reject) => {
    const hash = crypto.createHash('sha256');
    const stream = fs.createReadStream(filePath);
    stream.on('data', (chunk) => hash.update(chunk));
    stream.on('end', () => resolve(hash.digest('hex')));
    stream.on('error', reject);
  });
}

function isExcluded(relPath, excludes) {
  if (relPath === '' || relPath === '.') return false;
  const parts = relPath.split(path.sep);
  for (const ex of excludes) {
    if (parts.includes(ex)) return true;
    if (relPath === ex) return true;
  }
  return false;
}

async function* walkFiles(root, excludes) {
  async function* recur(dir) {
    const entries = await fs.promises.readdir(dir, { withFileTypes: true });
    entries.sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      const full = path.join(dir, entry.name);
      const rel = path.relative(root, full);
      if (isExcluded(rel, excludes)) continue;
      if (entry.isSymbolicLink()) {
        // Skip symlinks to avoid following them out of the tree or into cycles.
        continue;
      }
      if (entry.isDirectory()) {
        yield* recur(full);
      } else if (entry.isFile()) {
        yield { full, rel };
      }
    }
  }
  yield* recur(root);
}

module.exports = { hashFile, walkFiles, isExcluded };
