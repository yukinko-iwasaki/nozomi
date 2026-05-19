import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def run(*args: str, cwd: str | None = None) -> subprocess.CompletedProcess:
    """Invoke the CLI via `python -m data_integrity` so tests don't depend
    on the `data-integrity` console script being installed on PATH."""
    return subprocess.run(
        [sys.executable, "-m", "data_integrity", *args],
        capture_output=True,
        text=True,
        cwd=cwd,
    )


class InitVerifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, rel: str, content: bytes):
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_bytes(content)

    def test_init_then_verify_passes(self):
        self._write("a.txt", b"hello\n")
        self._write("b.txt", b"world\n")

        r = run("init", str(self.root), "--no-timestamp")
        self.assertEqual(r.returncode, 0, msg=r.stderr)
        self.assertIn("Hashed 2 file", r.stdout)
        self.assertTrue((self.root / ".integrity" / "manifest.json").exists())

        r = run("verify", str(self.root), "--no-timestamp")
        self.assertEqual(r.returncode, 0, msg=r.stderr)
        self.assertIn("OK: all 2 file", r.stdout)

    def test_verify_fails_when_file_modified(self):
        self._write("a.txt", b"original\n")
        self.assertEqual(run("init", str(self.root), "--no-timestamp").returncode, 0)
        (self.root / "a.txt").write_bytes(b"tampered\n")
        r = run("verify", str(self.root), "--no-timestamp")
        self.assertEqual(r.returncode, 1)
        self.assertIn("MISMATCH", r.stderr)
        self.assertIn("MODIFIED", r.stderr)
        self.assertIn("a.txt", r.stderr)

    def test_verify_reports_added_and_removed(self):
        self._write("keep.txt", b"k")
        self._write("gone.txt", b"g")
        self.assertEqual(run("init", str(self.root), "--no-timestamp").returncode, 0)
        (self.root / "gone.txt").unlink()
        (self.root / "new.txt").write_bytes(b"n")
        r = run("verify", str(self.root), "--no-timestamp")
        self.assertEqual(r.returncode, 1)
        self.assertIn("REMOVED", r.stderr)
        self.assertIn("ADDED", r.stderr)

    def test_init_refuses_to_overwrite_without_force(self):
        self._write("a.txt", b"x")
        self.assertEqual(run("init", str(self.root), "--no-timestamp").returncode, 0)
        r = run("init", str(self.root), "--no-timestamp")
        self.assertEqual(r.returncode, 1)
        self.assertIn("already exists", r.stderr)
        r = run("init", str(self.root), "--no-timestamp", "--force")
        self.assertEqual(r.returncode, 0)


class CompareTests(unittest.TestCase):
    def test_manifest_to_manifest_identical_and_divergent(self):
        with tempfile.TemporaryDirectory() as a_dir, tempfile.TemporaryDirectory() as b_dir:
            a, b = Path(a_dir), Path(b_dir)
            (a / "f.txt").write_bytes(b"same")
            (b / "f.txt").write_bytes(b"same")
            self.assertEqual(run("init", str(a), "--no-timestamp").returncode, 0)
            self.assertEqual(run("init", str(b), "--no-timestamp").returncode, 0)

            m1 = a / ".integrity" / "manifest.json"
            m2 = b / ".integrity" / "manifest.json"
            r = run("compare", str(m1), str(m2))
            self.assertEqual(r.returncode, 0, msg=r.stderr)
            self.assertIn("Match", r.stdout)

            (b / "f.txt").write_bytes(b"different")
            self.assertEqual(
                run("init", str(b), "--no-timestamp", "--force").returncode, 0
            )
            r = run("compare", str(m1), str(m2))
            self.assertEqual(r.returncode, 1)
            self.assertIn("DIFFERENT", r.stdout)
            self.assertIn("f.txt", r.stdout)

    def test_folder_to_folder_identical(self):
        with tempfile.TemporaryDirectory() as a_dir, tempfile.TemporaryDirectory() as b_dir:
            a, b = Path(a_dir), Path(b_dir)
            (a / "f.txt").write_bytes(b"same")
            (a / "sub").mkdir()
            (a / "sub" / "g.txt").write_bytes(b"nested")
            (b / "f.txt").write_bytes(b"same")
            (b / "sub").mkdir()
            (b / "sub" / "g.txt").write_bytes(b"nested")

            r = run("compare", str(a), str(b))
            self.assertEqual(r.returncode, 0, msg=r.stderr)
            self.assertIn("Match", r.stdout)
            self.assertIn("2 file", r.stdout)

    def test_folder_to_folder_reports_all_change_kinds(self):
        with tempfile.TemporaryDirectory() as a_dir, tempfile.TemporaryDirectory() as b_dir:
            a, b = Path(a_dir), Path(b_dir)
            (a / "same.txt").write_bytes(b"x")
            (a / "modified.txt").write_bytes(b"original")
            (a / "only-in-a.txt").write_bytes(b"a")
            (b / "same.txt").write_bytes(b"x")
            (b / "modified.txt").write_bytes(b"changed")
            (b / "only-in-b.txt").write_bytes(b"b")

            r = run("compare", str(a), str(b))
            self.assertEqual(r.returncode, 1)
            self.assertIn("DIFFERENT", r.stdout)
            self.assertIn("modified.txt", r.stdout)
            self.assertIn("only-in-a.txt", r.stdout)
            self.assertIn("only-in-b.txt", r.stdout)

    def test_folder_to_manifest_mixed(self):
        with tempfile.TemporaryDirectory() as a_dir, tempfile.TemporaryDirectory() as b_dir:
            a, b = Path(a_dir), Path(b_dir)
            (a / "f.txt").write_bytes(b"data")
            (b / "f.txt").write_bytes(b"data")
            # Only initialize one side; reviewer compares their unhashed folder
            # against the researcher's signed manifest.
            self.assertEqual(run("init", str(a), "--no-timestamp").returncode, 0)
            manifest = a / ".integrity" / "manifest.json"

            r = run("compare", str(b), str(manifest))
            self.assertEqual(r.returncode, 0, msg=r.stderr)
            self.assertIn("Match", r.stdout)

            (b / "f.txt").write_bytes(b"tampered")
            r = run("compare", str(b), str(manifest))
            self.assertEqual(r.returncode, 1)
            self.assertIn("DIFFERENT", r.stdout)

    def test_nonexistent_path_errors(self):
        r = run("compare", "/no/such/path", "/also/no")
        self.assertEqual(r.returncode, 1)
        self.assertIn("No such path", r.stderr)


class HelpAndErrorsTests(unittest.TestCase):
    def test_help_prints_usage(self):
        r = run("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("data-integrity", r.stdout)
        self.assertIn("init", r.stdout)
        self.assertIn("verify", r.stdout)

    def test_unknown_command_exits_nonzero(self):
        r = run("nope")
        # argparse exits 2 on unknown subcommand.
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
