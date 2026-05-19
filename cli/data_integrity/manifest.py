"""Manifest building, serialization, and diffing.

The on-disk byte representation of the manifest is what the OpenTimestamps
proof is bound to. `serialize_manifest` MUST stay stable: any change in
formatting would invalidate every previously-issued proof.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator, Sequence

MANIFEST_DIR = ".integrity"
MANIFEST_FILE = "manifest.json"
OTS_FILE = "manifest.json.ots"
MANIFEST_VERSION = 1
DEFAULT_EXCLUDES: tuple[str, ...] = (MANIFEST_DIR, ".git")

_CHUNK = 1 << 20  # 1 MiB


def hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def is_excluded(rel: Path, excludes: Sequence[str]) -> bool:
    return any(ex in rel.parts for ex in excludes)


def walk_files(root: Path, excludes: Sequence[str]) -> Iterator[tuple[Path, Path]]:
    excludes_set = set(excludes)
    for dirpath, dirnames, filenames in os.walk(root):
        # Prune excluded directories in-place so os.walk doesn't descend.
        dirnames[:] = sorted(d for d in dirnames if d not in excludes_set)
        for fn in sorted(filenames):
            full = Path(dirpath) / fn
            rel = full.relative_to(root)
            if is_excluded(rel, excludes):
                continue
            if full.is_symlink():
                continue
            yield full, rel


def _iso_now_ms() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def build_manifest(root: Path, extra_excludes: Iterable[str] = ()) -> dict:
    excludes = list(DEFAULT_EXCLUDES) + list(extra_excludes)
    files: list[dict] = []
    for full, rel in walk_files(root, excludes):
        files.append(
            {
                "path": str(rel).replace(os.sep, "/"),
                "size": full.stat().st_size,
                "sha256": hash_file(full),
            }
        )
    files.sort(key=lambda f: f["path"])
    return {
        "version": MANIFEST_VERSION,
        "algorithm": "sha256",
        "createdAt": _iso_now_ms(),
        "fileCount": len(files),
        "totalBytes": sum(f["size"] for f in files),
        "excludes": excludes,
        "files": files,
    }


def serialize_manifest(manifest: dict) -> bytes:
    # 2-space indent, trailing newline. Bound to the OTS proof — do not change.
    return (json.dumps(manifest, indent=2) + "\n").encode("utf-8")


def manifest_path(root: Path) -> Path:
    return root / MANIFEST_DIR / MANIFEST_FILE


def ots_path(root: Path) -> Path:
    return root / MANIFEST_DIR / OTS_FILE


def write_manifest(root: Path, manifest: dict) -> bytes:
    (root / MANIFEST_DIR).mkdir(parents=True, exist_ok=True)
    data = serialize_manifest(manifest)
    manifest_path(root).write_bytes(data)
    return data


def read_manifest(root: Path) -> dict:
    return json.loads(manifest_path(root).read_bytes())


def diff_manifests(expected: dict, actual: dict) -> list[dict]:
    a = {f["path"]: f for f in expected["files"]}
    b = {f["path"]: f for f in actual["files"]}
    out: list[dict] = []
    for p, fa in a.items():
        fb = b.get(p)
        if fb is None:
            out.append({"kind": "removed", "path": p})
        elif fb["sha256"] != fa["sha256"]:
            out.append(
                {
                    "kind": "modified",
                    "path": p,
                    "expected": fa["sha256"],
                    "actual": fb["sha256"],
                }
            )
    for p in b:
        if p not in a:
            out.append({"kind": "added", "path": p})
    return out
