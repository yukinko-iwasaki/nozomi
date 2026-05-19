#!/usr/bin/env node
const { initCommand, verifyCommand, upgradeCommand, compareCommand } = require('../lib/commands');

const USAGE = `data-integrity — hash a data folder and bind it to a third-party timestamp.

Usage:
  data-integrity init    [DIR] [--force] [--no-timestamp] [--exclude NAME]...
  data-integrity verify  [DIR] [--no-timestamp]
  data-integrity upgrade [DIR]
  data-integrity compare MANIFEST1 MANIFEST2

Commands:
  init      Walk DIR, hash every file, and write .integrity/manifest.json.
            Also requests an OpenTimestamps proof bound to the manifest bytes
            and saves it as .integrity/manifest.json.ots.
  verify    Re-hash files in DIR and compare to the manifest. Also verifies the
            OpenTimestamps proof, which proves the manifest existed before a
            given Bitcoin block was mined.
  upgrade   Upgrade a calendar-only proof to a full Bitcoin attestation. Safe
            to run repeatedly; only does work when an upgrade is available.
  compare   Compare two manifest files file-by-file (useful when a reviewer has
            their own copy of the data and wants to confirm it matches yours).

DIR defaults to the current directory. The manifest lives in DIR/.integrity/.
`;

async function main() {
  const [cmd, ...rest] = process.argv.slice(2);
  switch (cmd) {
    case 'init':
      return initCommand(rest);
    case 'verify':
      return verifyCommand(rest);
    case 'upgrade':
      return upgradeCommand(rest);
    case 'compare':
      return compareCommand(rest);
    case undefined:
    case '-h':
    case '--help':
      process.stdout.write(USAGE);
      return;
    default:
      process.stderr.write(`Unknown command: ${cmd}\n\n${USAGE}`);
      process.exit(2);
  }
}

main().catch((err) => {
  process.stderr.write(`${err.message}\n`);
  process.exit(1);
});
