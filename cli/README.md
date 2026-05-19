# data-integrity

A CLI tool for proving research data has not changed since collection.

## What it does

When a researcher finishes collecting data, they run `data-integrity init`
on the data folder. The tool:

1. Walks the folder, computes a SHA-256 hash of every file, and writes a
   manifest (`.integrity/manifest.json`) listing each file with its size
   and hash.
2. Submits the manifest bytes to the [OpenTimestamps][ots] calendar
   servers, which return a proof that gets anchored to a Bitcoin block
   within a few hours. The proof is saved as
   `.integrity/manifest.json.ots`.

Later, anyone with the data folder (and the two `.integrity/` files) can
run `data-integrity verify` to confirm:

- the files still match the recorded hashes, **and**
- the manifest existed before a specific Bitcoin block was mined — i.e.
  before a verifiable point in time that the researcher could not have
  retroactively faked.

A reviewer with their own copy of the data can also run
`data-integrity compare` to confirm their copy matches. The two arguments
can each be either a data folder or a manifest file:

```sh
# Folder vs folder (hashes both on the fly — neither needs `init` first)
data-integrity compare ~/their-copy ~/your-copy

# Folder vs the researcher's signed manifest
data-integrity compare ~/their-copy ~/your-copy/.integrity/manifest.json

# Manifest vs manifest (no re-hashing — fast)
data-integrity compare ~/their-copy/.integrity/manifest.json \
                       ~/your-copy/.integrity/manifest.json
```

## Why timestamping matters

A folder of file hashes alone only proves the files match the hashes —
it does **not** prove *when* the hashes were computed. A researcher who
wanted to tamper could edit the data first, then hash. The
OpenTimestamps proof fixes this: it binds the manifest's contents to a
Bitcoin block header, which gives an independent third party an upper
bound on when the manifest came into existence. Anyone can verify the
anchor.

## Install

Requires Python 3.9+.

```sh
cd cli
pip install .
```

This installs the `data-integrity` command and pulls in
`opentimestamps-client`, which provides the `ots` binary used for
stamping and verification.

For development:

```sh
pip install -e .
python -m unittest discover -s tests
```

## Usage

```sh
# After finishing data collection
data-integrity init ~/experiments/2026-04-trial-7

# Several hours later, upgrade the calendar proof to a Bitcoin attestation
data-integrity upgrade ~/experiments/2026-04-trial-7

# Anytime: verify nothing has changed and the timestamp checks out
data-integrity verify ~/experiments/2026-04-trial-7

# Reviewer compares their copy of the data against yours
# (each arg can be a folder or a manifest.json — any combination works)
data-integrity compare ~/their-copy ~/your-copy/.integrity/manifest.json
```

You can also run without installing: `python -m data_integrity <args>`.

### Flags

- `init [DIR]` — `--force` to overwrite, `--no-timestamp` to skip the OTS
  request (offline use), `--exclude NAME` to skip a directory or filename
  (repeatable). `.integrity` and `.git` are always excluded.
- `verify [DIR]` — `--no-timestamp` to skip OTS verification.
- `upgrade [DIR]` — re-asks calendars to upgrade the pending proof. Safe
  to re-run.
- `compare PATH1 PATH2` — compare two locations file-by-file. Each path
  may be a data folder (hashed on the fly) or a manifest JSON file. Exit
  0 if identical, 1 if any difference.

## What gets stored

```
DIR/
  .integrity/
    manifest.json       # human-readable: file paths, sizes, SHA-256 hashes
    manifest.json.ots   # binary OpenTimestamps proof for manifest.json
```

Both files must travel alongside the data for verification to work.

## Trust model

- **Hash check** (no network needed): catches accidental changes, bit
  rot, or sloppy edits.
- **Timestamp check** (uses public Bitcoin block-explorer APIs by
  default; can be pointed at a local Bitcoin node): proves the manifest
  existed before a specific Bitcoin block, which constrains when
  tampering could have happened.

## Limitations

- Symlinks are skipped (not followed, not recorded).
- File permissions and mtimes are not recorded — content only.
- The timestamp proves the manifest existed *before* a Bitcoin block,
  not that the data is correct or that it was honestly collected. It
  catches *post-hoc* tampering, not fraud at collection time.
- An attacker who controlled the researcher's machine at the moment of
  `init` could still hash a doctored dataset. The timestamp binds the
  data to *no later than* the block height, not *no earlier than*
  collection.

[ots]: https://opentimestamps.org/
