"""Wrapper around the `ots` CLI from opentimestamps-client.

We shell out rather than calling the library so we get the canonical
implementation's behavior (calendar selection, Bitcoin verification via
block explorers, etc.) for free.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class TimestampError(Exception):
    pass


@dataclass
class VerifyResult:
    kind: str  # "anchored" | "pending" | "failed"
    message: str

    @property
    def ok(self) -> bool:
        return self.kind in ("anchored", "pending")


def _ots_binary() -> str:
    p = shutil.which("ots")
    if not p:
        raise TimestampError(
            "The `ots` command is not on PATH. Install it with "
            "`pip install opentimestamps-client`, or pass --no-timestamp to skip."
        )
    return p


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True)


def stamp(manifest_file: Path) -> Path:
    """Create manifest.json.ots beside manifest_file. Returns the .ots path."""
    ots = _ots_binary()
    proc = _run([ots, "stamp", str(manifest_file)])
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip()
        raise TimestampError(f"`ots stamp` failed (exit {proc.returncode}): {msg}")
    out = manifest_file.with_name(manifest_file.name + ".ots")
    if not out.exists():
        raise TimestampError(f"`ots stamp` did not produce {out}")
    return out


def verify(manifest_file: Path) -> VerifyResult:
    """Verify the .ots proof for manifest_file.

    The `ots` CLI looks for the sibling `<manifest_file>.ots` automatically.
    Exit codes:
      - 0: at least one calendar has anchored the proof to a Bitcoin block.
      - non-zero: either the proof is still pending Bitcoin confirmation, or
        verification actually failed (e.g. file content doesn't match).
    We distinguish pending from failed by looking for "pending" in the output.
    """
    ots = _ots_binary()
    ots_file = manifest_file.with_name(manifest_file.name + ".ots")
    if not ots_file.exists():
        raise TimestampError(f"No timestamp proof at {ots_file}")
    proc = _run([ots, "verify", str(ots_file)])
    text = (proc.stdout + proc.stderr).strip()
    lowered = text.lower()
    if proc.returncode == 0:
        if "success" in lowered or "bitcoin block" in lowered:
            return VerifyResult("anchored", text)
        # ots exited 0 without a clear success message — treat as pending and
        # surface the raw output so the operator can see why.
        return VerifyResult("pending", text)
    # Non-zero exit. "Pending" wording across all calendars means the proof
    # was accepted but no Bitcoin block has anchored it yet, which is not a
    # verification failure.
    if "pending" in lowered and "failed" not in lowered and "does not match" not in lowered:
        return VerifyResult("pending", text)
    return VerifyResult("failed", text or f"`ots verify` exited {proc.returncode}")


def upgrade(manifest_file: Path) -> tuple[bool, str]:
    """Try to upgrade a pending proof to a full Bitcoin attestation.

    Returns (changed, message). `changed` is True iff the proof was modified.
    """
    ots = _ots_binary()
    ots_file = manifest_file.with_name(manifest_file.name + ".ots")
    if not ots_file.exists():
        raise TimestampError(f"No timestamp proof at {ots_file}")
    before = ots_file.read_bytes()
    proc = _run([ots, "upgrade", str(ots_file)])
    text = (proc.stdout + proc.stderr).strip()
    if proc.returncode != 0:
        raise TimestampError(f"`ots upgrade` failed: {text}")
    after = ots_file.read_bytes()
    return after != before, text
