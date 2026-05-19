const fs = require('fs');
const path = require('path');
const {
  buildManifest,
  serializeManifest,
  writeManifest,
  readManifestBytes,
  parseManifest,
  diffManifests,
  manifestPath,
  otsPath,
} = require('./manifest');
const ts = require('./timestamp');

function parseFlags(args, allowed) {
  const opts = {};
  const positional = [];
  let i = 0;
  while (i < args.length) {
    const arg = args[i];
    if (arg.startsWith('--')) {
      const def = allowed[arg];
      if (!def) throw new Error(`Unknown flag: ${arg}`);
      if (def.takesValue) {
        const value = args[i + 1];
        if (value === undefined) throw new Error(`Flag ${arg} requires a value.`);
        opts[def.name] = (opts[def.name] || []).concat(value);
        i += 2;
      } else {
        opts[def.name] = true;
        i += 1;
      }
    } else {
      positional.push(arg);
      i += 1;
    }
  }
  return { opts, positional };
}

async function exists(p) {
  try {
    await fs.promises.stat(p);
    return true;
  } catch (e) {
    if (e.code === 'ENOENT') return false;
    throw e;
  }
}

async function initCommand(argv) {
  const { opts, positional } = parseFlags(argv, {
    '--force': { name: 'force' },
    '--no-timestamp': { name: 'noTimestamp' },
    '--exclude': { name: 'exclude', takesValue: true },
  });
  const root = path.resolve(positional[0] || '.');
  const st = await fs.promises.stat(root).catch(() => null);
  if (!st || !st.isDirectory()) {
    throw new Error(`Not a directory: ${root}`);
  }

  if (!opts.force && (await exists(manifestPath(root)))) {
    throw new Error(
      `Manifest already exists at ${manifestPath(root)}. Use --force to overwrite.`,
    );
  }

  process.stdout.write(`Hashing files in ${root}...\n`);
  const manifest = await buildManifest(root, { extraExcludes: opts.exclude || [] });
  process.stdout.write(
    `Hashed ${manifest.fileCount} file(s), ${manifest.totalBytes} byte(s).\n`,
  );

  const bytes = await writeManifest(root, manifest);
  process.stdout.write(`Wrote manifest: ${manifestPath(root)}\n`);

  if (opts.noTimestamp) {
    process.stdout.write(
      'Skipped timestamping (--no-timestamp). The manifest alone only proves ' +
        'the files match the recorded hashes; it does not prove when the hashes were computed.\n',
    );
    return;
  }

  process.stdout.write('Requesting timestamp from OpenTimestamps calendars...\n');
  try {
    const otsBytes = await ts.stamp(bytes);
    await fs.promises.writeFile(otsPath(root), otsBytes);
    process.stdout.write(`Wrote timestamp proof: ${otsPath(root)}\n`);
    process.stdout.write(
      'NOTE: The proof currently anchors to calendar servers. Run ' +
        '`data-integrity upgrade` after ~1-6 hours to upgrade it to a Bitcoin attestation.\n',
    );
  } catch (err) {
    process.stderr.write(
      `WARNING: timestamping failed (${err.message}). Manifest was still written. ` +
        'Re-run `data-integrity stamp` or `data-integrity init --force` when you have network access.\n',
    );
    process.exitCode = 1;
  }
}

async function verifyCommand(argv) {
  const { opts, positional } = parseFlags(argv, {
    '--no-timestamp': { name: 'noTimestamp' },
  });
  const root = path.resolve(positional[0] || '.');

  const manifestBytes = await readManifestBytes(root).catch((e) => {
    if (e.code === 'ENOENT') {
      throw new Error(`No manifest at ${manifestPath(root)}. Run \`data-integrity init\` first.`);
    }
    throw e;
  });
  const manifest = parseManifest(manifestBytes);

  process.stdout.write(`Re-hashing files in ${root}...\n`);
  const current = await buildManifest(root, {
    extraExcludes: (manifest.excludes || []).filter((e) => e !== '.integrity' && e !== '.git'),
  });

  const changes = diffManifests(manifest, current);
  let ok = true;
  if (changes.length === 0) {
    process.stdout.write(`OK: all ${manifest.fileCount} file(s) match the manifest.\n`);
  } else {
    ok = false;
    process.stderr.write(`MISMATCH: ${changes.length} change(s) detected:\n`);
    for (const c of changes) {
      if (c.kind === 'modified') {
        process.stderr.write(`  MODIFIED  ${c.path}\n`);
      } else if (c.kind === 'added') {
        process.stderr.write(`  ADDED     ${c.path}\n`);
      } else if (c.kind === 'removed') {
        process.stderr.write(`  REMOVED   ${c.path}\n`);
      }
    }
    process.exitCode = 1;
  }

  if (opts.noTimestamp) return;

  const ots = await fs.promises.readFile(otsPath(root)).catch((e) => {
    if (e.code === 'ENOENT') return null;
    throw e;
  });
  if (!ots) {
    process.stdout.write('(No timestamp proof found. Manifest hash-checks only.)\n');
    return;
  }

  try {
    const result = await ts.verify(manifestBytes, ots);
    const attestations = result || {};
    const entries = Object.entries(attestations);
    if (entries.length === 0) {
      process.stdout.write(
        'Timestamp proof is pending Bitcoin confirmation. The calendars accepted ' +
          'the request but it has not yet been anchored to a block. Run ' +
          '`data-integrity upgrade` later.\n',
      );
    } else {
      for (const [chain, attestation] of entries) {
        const date = new Date(attestation.timestamp * 1000).toISOString();
        process.stdout.write(`Timestamp anchored to ${chain} at ${date}.\n`);
      }
    }
  } catch (err) {
    process.stderr.write(`Timestamp verification FAILED: ${err.message}\n`);
    process.exitCode = 1;
    ok = false;
  }

  return ok;
}

async function upgradeCommand(argv) {
  const { positional } = parseFlags(argv, {});
  const root = path.resolve(positional[0] || '.');
  const p = otsPath(root);
  const bytes = await fs.promises.readFile(p).catch((e) => {
    if (e.code === 'ENOENT') {
      throw new Error(`No timestamp proof at ${p}.`);
    }
    throw e;
  });
  const { changed, bytes: newBytes } = await ts.upgrade(bytes);
  if (changed) {
    await fs.promises.writeFile(p, newBytes);
    process.stdout.write(`Upgraded timestamp proof at ${p}.\n`);
  } else {
    process.stdout.write(
      'No upgrade available yet. Calendars typically need 1-6 hours to anchor to a Bitcoin block.\n',
    );
  }
}

async function compareCommand(argv) {
  const { positional } = parseFlags(argv, {});
  const [p1, p2] = positional;
  if (!p1 || !p2) {
    throw new Error('Usage: data-integrity compare <manifest1.json> <manifest2.json>');
  }
  const m1 = JSON.parse(await fs.promises.readFile(p1, 'utf8'));
  const m2 = JSON.parse(await fs.promises.readFile(p2, 'utf8'));

  const diffs = diffManifests(m1, m2);
  if (diffs.length === 0) {
    process.stdout.write(`Manifests are identical (${m1.fileCount} file(s)).\n`);
    return;
  }
  process.stdout.write(`Manifests differ (${diffs.length} difference(s)):\n`);
  for (const d of diffs) {
    if (d.kind === 'added') process.stdout.write(`  ONLY IN ${p2}: ${d.path}\n`);
    else if (d.kind === 'removed') process.stdout.write(`  ONLY IN ${p1}: ${d.path}\n`);
    else process.stdout.write(`  DIFFERENT: ${d.path}\n`);
  }
  process.exitCode = 1;
}

module.exports = { initCommand, verifyCommand, upgradeCommand, compareCommand };
