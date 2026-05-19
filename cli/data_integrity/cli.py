"""Command-line entry point for `data-integrity`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import manifest as M
from . import timestamp as TS


def _die(msg: str, code: int = 1) -> None:
    print(msg, file=sys.stderr)
    sys.exit(code)


def cmd_init(args: argparse.Namespace) -> None:
    root = Path(args.dir).resolve()
    if not root.is_dir():
        _die(f"Not a directory: {root}")

    mpath = M.manifest_path(root)
    if mpath.exists() and not args.force:
        _die(f"Manifest already exists at {mpath}. Use --force to overwrite.")

    print(f"Hashing files in {root}...")
    manifest = M.build_manifest(root, extra_excludes=args.exclude or [])
    print(f"Hashed {manifest['fileCount']} file(s), {manifest['totalBytes']} byte(s).")

    M.write_manifest(root, manifest)
    print(f"Wrote manifest: {mpath}")

    if args.no_timestamp:
        print(
            "Skipped timestamping (--no-timestamp). The manifest alone only proves "
            "the files match the recorded hashes; it does not prove WHEN the hashes "
            "were computed."
        )
        return

    print("Requesting timestamp from OpenTimestamps calendars...")
    try:
        TS.stamp(mpath)
    except TS.TimestampError as e:
        print(f"WARNING: {e}", file=sys.stderr)
        print("Manifest was still written. Re-run after fixing the issue.", file=sys.stderr)
        sys.exit(1)
    print(f"Wrote timestamp proof: {M.ots_path(root)}")
    print(
        "NOTE: The proof currently anchors to calendar servers. Run "
        "`data-integrity upgrade` after ~1-6 hours to upgrade it to a Bitcoin attestation."
    )


def cmd_verify(args: argparse.Namespace) -> None:
    root = Path(args.dir).resolve()
    mpath = M.manifest_path(root)
    if not mpath.exists():
        _die(f"No manifest at {mpath}. Run `data-integrity init` first.")

    expected = json.loads(mpath.read_bytes())
    extra = [e for e in expected.get("excludes", []) if e not in M.DEFAULT_EXCLUDES]

    print(f"Re-hashing files in {root}...")
    actual = M.build_manifest(root, extra_excludes=extra)

    changes = M.diff_manifests(expected, actual)
    ok = True
    if not changes:
        print(f"OK: all {expected['fileCount']} file(s) match the manifest.")
    else:
        ok = False
        print(f"MISMATCH: {len(changes)} change(s) detected:", file=sys.stderr)
        for c in changes:
            print(f"  {c['kind'].upper():<9} {c['path']}", file=sys.stderr)

    if not args.no_timestamp:
        if not M.ots_path(root).exists():
            print("(No timestamp proof found. Manifest hash-checks only.)")
        else:
            try:
                r = TS.verify(mpath)
            except TS.TimestampError as e:
                print(f"Could not verify timestamp: {e}", file=sys.stderr)
                ok = False
            else:
                if r.kind == "anchored":
                    print(f"Timestamp anchored to Bitcoin: {r.message}")
                elif r.kind == "pending":
                    print(
                        "Timestamp proof is pending Bitcoin confirmation. "
                        "Run `data-integrity upgrade` later."
                    )
                    if r.message:
                        print(r.message)
                else:
                    print(f"Timestamp verification FAILED: {r.message}", file=sys.stderr)
                    ok = False

    if not ok:
        sys.exit(1)


def cmd_upgrade(args: argparse.Namespace) -> None:
    root = Path(args.dir).resolve()
    if not M.ots_path(root).exists():
        _die(f"No timestamp proof at {M.ots_path(root)}.")
    try:
        changed, msg = TS.upgrade(M.manifest_path(root))
    except TS.TimestampError as e:
        _die(str(e))
    if changed:
        print(f"Upgraded timestamp proof at {M.ots_path(root)}.")
    else:
        print(
            "No upgrade available yet. Calendars typically need 1-6 hours to "
            "anchor to a Bitcoin block."
        )
    if msg:
        print(msg)


def _load_for_compare(arg: str) -> dict:
    """Resolve a positional `compare` argument to a manifest dict.

    - If it points to a directory, hash the directory on the fly (no need to
      have run `init` there first).
    - Otherwise treat it as a manifest JSON file.
    """
    p = Path(arg)
    if p.is_dir():
        print(f"Hashing {p}...", file=sys.stderr)
        return M.build_manifest(p)
    if not p.exists():
        _die(f"No such path: {p}")
    return json.loads(p.read_bytes())


def cmd_compare(args: argparse.Namespace) -> None:
    m1 = _load_for_compare(args.path1)
    m2 = _load_for_compare(args.path2)
    diffs = M.diff_manifests(m1, m2)
    if not diffs:
        print(f"Match: {m1['fileCount']} file(s) identical between {args.path1} and {args.path2}.")
        return
    print(f"Differ ({len(diffs)} difference(s)) between {args.path1} and {args.path2}:")
    for d in diffs:
        if d["kind"] == "added":
            print(f"  ONLY IN {args.path2}: {d['path']}")
        elif d["kind"] == "removed":
            print(f"  ONLY IN {args.path1}: {d['path']}")
        else:
            print(f"  DIFFERENT: {d['path']}")
    sys.exit(1)


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="data-integrity",
        description=(
            "Hash a data folder and bind the result to a third-party timestamp, "
            "so reviewers can verify the data has not changed since collection."
        ),
    )
    sub = p.add_subparsers(dest="command", required=True)

    pi = sub.add_parser(
        "init",
        help="Walk DIR, hash every file, write manifest, request OpenTimestamps proof.",
    )
    pi.add_argument("dir", nargs="?", default=".")
    pi.add_argument("--force", action="store_true", help="Overwrite an existing manifest.")
    pi.add_argument("--no-timestamp", action="store_true", help="Skip the OTS request.")
    pi.add_argument(
        "--exclude",
        action="append",
        metavar="NAME",
        help="Additional directory/file name to skip (repeatable).",
    )
    pi.set_defaults(func=cmd_init)

    pv = sub.add_parser("verify", help="Re-hash files and check the OTS proof.")
    pv.add_argument("dir", nargs="?", default=".")
    pv.add_argument("--no-timestamp", action="store_true", help="Skip OTS verification.")
    pv.set_defaults(func=cmd_verify)

    pu = sub.add_parser("upgrade", help="Upgrade a pending OTS proof to a Bitcoin attestation.")
    pu.add_argument("dir", nargs="?", default=".")
    pu.set_defaults(func=cmd_upgrade)

    pc = sub.add_parser(
        "compare",
        help="Compare two data folders or two manifest files (any combination).",
        description=(
            "Compare two locations file-by-file. Each argument can be either a data "
            "folder (which gets hashed on the fly) or a manifest JSON file."
        ),
    )
    pc.add_argument("path1", help="Folder or manifest.json")
    pc.add_argument("path2", help="Folder or manifest.json")
    pc.set_defaults(func=cmd_compare)

    return p


def main(argv: list[str] | None = None) -> None:
    args = _build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
