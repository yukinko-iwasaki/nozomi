import json
import tempfile
import unittest
from pathlib import Path

from data_integrity import manifest as M


class IsExcludedTests(unittest.TestCase):
    def test_matches_top_level(self):
        self.assertTrue(M.is_excluded(Path(".git"), [".git"]))

    def test_matches_anywhere_in_path(self):
        self.assertTrue(M.is_excluded(Path(".git/objects/abc"), [".git"]))
        self.assertTrue(M.is_excluded(Path("sub/.git/HEAD"), [".git"]))

    def test_non_match(self):
        self.assertFalse(M.is_excluded(Path("foo/bar.csv"), [".git"]))


class BuildManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, rel: str, content: bytes):
        full = self.root / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(content)

    def test_hashes_files_and_excludes_integrity_dir(self):
        self._write("a.txt", b"hello\n")
        self._write("sub/b.txt", b"world\n")
        self._write(".integrity/manifest.json", b'{"should":"be ignored"}')

        m = M.build_manifest(self.root)
        self.assertEqual(m["fileCount"], 2)
        self.assertEqual(m["totalBytes"], 12)
        self.assertEqual([f["path"] for f in m["files"]], ["a.txt", "sub/b.txt"])
        # SHA-256 of "hello\n"
        self.assertEqual(
            m["files"][0]["sha256"],
            "5891b5b522d5df086d0ff0b110fbd9d21bb4fc7163af34d08286a2e846f6be03",
        )

    def test_paths_use_forward_slashes(self):
        self._write("a/b/c.txt", b"x")
        m = M.build_manifest(self.root)
        self.assertEqual(m["files"][0]["path"], "a/b/c.txt")

    def test_two_builds_produce_identical_file_lists(self):
        self._write("a.txt", b"hello")
        m1 = M.build_manifest(self.root)
        m2 = M.build_manifest(self.root)
        # createdAt differs, but the files section should be byte-equal.
        self.assertEqual(m1["files"], m2["files"])

    def test_extra_excludes(self):
        self._write("keep.txt", b"k")
        self._write("data/skip.txt", b"s")
        m = M.build_manifest(self.root, extra_excludes=["data"])
        self.assertEqual([f["path"] for f in m["files"]], ["keep.txt"])
        self.assertIn("data", m["excludes"])


class SerializeAndIOTests(unittest.TestCase):
    def test_serialize_is_stable(self):
        m = {
            "version": 1,
            "algorithm": "sha256",
            "createdAt": "2026-05-19T00:00:00.000Z",
            "fileCount": 1,
            "totalBytes": 6,
            "excludes": [".integrity", ".git"],
            "files": [{"path": "a.txt", "size": 6, "sha256": "deadbeef"}],
        }
        b1 = M.serialize_manifest(m)
        b2 = M.serialize_manifest(m)
        self.assertEqual(b1, b2)
        self.assertTrue(b1.endswith(b"\n"))

    def test_write_then_read_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "a.txt").write_bytes(b"hello\n")
            m = M.build_manifest(root)
            written = M.write_manifest(root, m)
            on_disk = M.manifest_path(root).read_bytes()
            self.assertEqual(written, on_disk)
            parsed = json.loads(on_disk)
            self.assertEqual(parsed["files"], m["files"])


class DiffManifestsTests(unittest.TestCase):
    def test_detects_added_removed_modified(self):
        expected = {
            "files": [
                {"path": "a.txt", "sha256": "aa", "size": 1},
                {"path": "b.txt", "sha256": "bb", "size": 1},
                {"path": "c.txt", "sha256": "cc", "size": 1},
            ]
        }
        actual = {
            "files": [
                {"path": "a.txt", "sha256": "aa", "size": 1},  # unchanged
                {"path": "b.txt", "sha256": "BB", "size": 1},  # modified
                # c.txt removed
                {"path": "d.txt", "sha256": "dd", "size": 1},  # added
            ]
        }
        kinds = {}
        for d in M.diff_manifests(expected, actual):
            kinds.setdefault(d["kind"], []).append(d["path"])
        self.assertEqual(
            kinds,
            {"modified": ["b.txt"], "removed": ["c.txt"], "added": ["d.txt"]},
        )

    def test_identical_returns_no_changes(self):
        m = {"files": [{"path": "a.txt", "sha256": "aa", "size": 1}]}
        self.assertEqual(M.diff_manifests(m, m), [])


if __name__ == "__main__":
    unittest.main()
