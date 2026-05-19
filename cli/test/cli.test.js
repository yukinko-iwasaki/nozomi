const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { spawnSync } = require('node:child_process');

const BIN = path.join(__dirname, '..', 'bin', 'data-integrity.js');

async function tmpDir() {
  return fs.promises.mkdtemp(path.join(os.tmpdir(), 'data-integrity-cli-'));
}

function run(args, opts = {}) {
  return spawnSync(process.execPath, [BIN, ...args], { encoding: 'utf8', ...opts });
}

test('init --no-timestamp produces a manifest; verify --no-timestamp passes', async () => {
  const root = await tmpDir();
  await fs.promises.writeFile(path.join(root, 'a.txt'), 'hello\n');
  await fs.promises.writeFile(path.join(root, 'b.txt'), 'world\n');

  const init = run(['init', root, '--no-timestamp']);
  assert.equal(init.status, 0, `init failed: ${init.stderr}`);
  assert.match(init.stdout, /Hashed 2 file/);
  assert.ok(fs.existsSync(path.join(root, '.integrity', 'manifest.json')));

  const verify = run(['verify', root, '--no-timestamp']);
  assert.equal(verify.status, 0, `verify failed: ${verify.stderr}`);
  assert.match(verify.stdout, /OK: all 2 file/);
});

test('verify fails (exit 1) when a file has been modified', async () => {
  const root = await tmpDir();
  await fs.promises.writeFile(path.join(root, 'a.txt'), 'original\n');

  const init = run(['init', root, '--no-timestamp']);
  assert.equal(init.status, 0);

  await fs.promises.writeFile(path.join(root, 'a.txt'), 'tampered\n');

  const verify = run(['verify', root, '--no-timestamp']);
  assert.equal(verify.status, 1);
  assert.match(verify.stderr, /MISMATCH/);
  assert.match(verify.stderr, /MODIFIED.*a\.txt/);
});

test('verify reports added and removed files', async () => {
  const root = await tmpDir();
  await fs.promises.writeFile(path.join(root, 'keep.txt'), 'k');
  await fs.promises.writeFile(path.join(root, 'gone.txt'), 'g');

  const init = run(['init', root, '--no-timestamp']);
  assert.equal(init.status, 0);

  await fs.promises.unlink(path.join(root, 'gone.txt'));
  await fs.promises.writeFile(path.join(root, 'new.txt'), 'n');

  const verify = run(['verify', root, '--no-timestamp']);
  assert.equal(verify.status, 1);
  assert.match(verify.stderr, /REMOVED.*gone\.txt/);
  assert.match(verify.stderr, /ADDED.*new\.txt/);
});

test('init without --force refuses to overwrite an existing manifest', async () => {
  const root = await tmpDir();
  await fs.promises.writeFile(path.join(root, 'a.txt'), 'x');

  assert.equal(run(['init', root, '--no-timestamp']).status, 0);
  const second = run(['init', root, '--no-timestamp']);
  assert.equal(second.status, 1);
  assert.match(second.stderr, /already exists/);

  const forced = run(['init', root, '--no-timestamp', '--force']);
  assert.equal(forced.status, 0);
});

test('compare reports identical and divergent manifests', async () => {
  const a = await tmpDir();
  const b = await tmpDir();
  await fs.promises.writeFile(path.join(a, 'f.txt'), 'same');
  await fs.promises.writeFile(path.join(b, 'f.txt'), 'same');
  assert.equal(run(['init', a, '--no-timestamp']).status, 0);
  assert.equal(run(['init', b, '--no-timestamp']).status, 0);

  const m1 = path.join(a, '.integrity', 'manifest.json');
  const m2 = path.join(b, '.integrity', 'manifest.json');
  const identical = run(['compare', m1, m2]);
  assert.equal(identical.status, 0);
  assert.match(identical.stdout, /identical/);

  // Tamper with b and rebuild
  await fs.promises.writeFile(path.join(b, 'f.txt'), 'different');
  assert.equal(run(['init', b, '--no-timestamp', '--force']).status, 0);
  const diff = run(['compare', m1, m2]);
  assert.equal(diff.status, 1);
  assert.match(diff.stdout, /DIFFERENT.*f\.txt/);
});

test('--help prints usage', () => {
  const r = run(['--help']);
  assert.equal(r.status, 0);
  assert.match(r.stdout, /data-integrity/);
  assert.match(r.stdout, /init/);
  assert.match(r.stdout, /verify/);
});

test('unknown command exits 2 with usage', () => {
  const r = run(['nope']);
  assert.equal(r.status, 2);
  assert.match(r.stderr, /Unknown command/);
});
