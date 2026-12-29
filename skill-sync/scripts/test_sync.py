"""Exercise only temporary fixtures on Windows and Linux."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import codex_links

from codex_links import reconcile, indirect, windows_instructions, points_to
from sync_files import decision, mirror, rules


class SyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "user name"
        self.cursor = self.home / ".cursor"
        self.repo = self.cursor / "skills-repo"
        self.live = self.cursor / "skills"
        self.live.mkdir(parents=True)
        self.repo.mkdir()

    def test_repo_scan(self):
        (self.repo / ".git").mkdir()
        (self.repo / "README.md").write_bytes(b"readme")
        (self.repo / "skill-sync").mkdir()
        (self.repo / "skill-sync/SKILL.md").write_bytes(b"skill")
        with patch.object(Path, "home", return_value=self.home), patch(
            "sys.argv", ["codex_links.py", "--skills-only", "--apply"]
        ):
            self.assertEqual(codex_links.main(), 0)
        self.assertTrue(indirect(self.home / ".agents/skills/skill-sync"))
        self.assertFalse((self.home / ".codex/AGENTS.md").exists())

    def test_directory_link(self):
        dst = self.home / "link"
        self.assertTrue(reconcile(dst, self.live, True))
        self.assertTrue(indirect(dst))
        self.assertTrue(reconcile(dst, self.live, False))
        self.assertFalse(reconcile(dst, self.repo, True))

    def test_dangling_directory(self):
        dst = self.home / "broken"
        self.assertTrue(reconcile(dst, self.live, True))
        self.live.rmdir()
        self.assertTrue(indirect(dst))
        self.assertTrue(points_to(dst, self.live))

    def test_block_nested_link(self):
        src = self.live / "demo"
        src.mkdir()
        (src / "SKILL.md").write_bytes(b"demo")
        self.assertTrue(reconcile(src / "linked", self.repo, True))
        with self.assertRaises(ValueError):
            mirror(self.cursor, self.live, "demo", "backup", True)
        self.assertFalse((self.repo / "demo").exists())

    def test_deleted_rule(self):
        src = self.repo / "rules/test.mdc"
        src.parent.mkdir()
        src.write_bytes(b"rule")
        self.assertTrue(rules(self.cursor, "pull"))
        dst = self.cursor / "rules/test.mdc"
        dst.unlink()
        self.assertFalse(rules(self.cursor, "pull"))
        self.assertFalse(dst.exists())

    def test_managed_copy(self):
        src = self.repo / "codex/AGENTS.md"
        src.parent.mkdir()
        dst = self.home / "AGENTS.md"
        src.write_bytes(b"one")
        self.assertFalse(windows_instructions(dst, src, False))
        self.assertFalse(dst.exists())
        self.assertTrue(windows_instructions(dst, src, True))
        src.write_bytes(b"two")
        self.assertTrue(windows_instructions(dst, src, True))
        self.assertEqual(dst.read_bytes(), b"two")
        dst.write_bytes(b"local")
        self.assertFalse(windows_instructions(dst, src, True))
        self.assertEqual(dst.read_bytes(), b"local")

    def test_decisions(self):
        for a, b, c, expected in [
            (1, 1, None, "same"), (1, 2, None, "BLOCK"), (1, 2, 3, "BLOCK"),
            (1, 2, 1, "pull"), (1, 2, 2, "collect"), (None, 2, 2, "BLOCK"),
            (1, None, 1, "BLOCK"), (None, 2, None, "pull"), (1, None, None, "collect")
        ]:
            self.assertEqual(decision(a, b, c), expected)

    def test_rules(self):
        src = self.repo / "rules/test.mdc"
        src.parent.mkdir()
        src.write_bytes(b"one")
        dst = self.cursor / "rules/test.mdc"
        self.assertTrue(rules(self.cursor, "check"))
        self.assertFalse(dst.exists())
        self.assertTrue(rules(self.cursor, "pull"))
        dst.write_bytes(b"local")
        self.assertTrue(rules(self.cursor, "collect"))
        self.assertEqual(src.read_bytes(), b"local")
        dst.write_bytes(b"edit")
        src.write_bytes(b"upstream")
        self.assertFalse(rules(self.cursor, "pull"))
        self.assertEqual(dst.read_bytes(), b"edit")

    def test_mirror(self):
        src = self.live / "demo"
        src.mkdir()
        (src / "SKILL.md").write_bytes(b"data")
        self.assertFalse(mirror(self.cursor, self.live, "demo", "backup", False))
        self.assertFalse((self.repo / "demo").exists())
        self.assertTrue(mirror(self.cursor, self.live, "demo", "backup", True))
        (src / "old").write_bytes(b"old")
        self.assertTrue(mirror(self.cursor, self.live, "demo", "restore", True))
        self.assertFalse((src / "old").exists())
        for bad in ("..", "rules", "codex", "../demo"):
            with self.assertRaises(ValueError):
                mirror(self.cursor, self.live, bad, "backup", True)


if __name__ == "__main__":
    unittest.main()
