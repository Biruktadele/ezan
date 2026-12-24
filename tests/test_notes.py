"""
Unit Tests for Week 03 Obsidian Vault & Local Notes Integration.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from core.notes import ObsidianVault


class TestObsidianVault(unittest.TestCase):
    def test_search_read_append_and_path_traversal_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = ObsidianVault(vault_path=Path(tmp))
            note = Path(tmp) / "01 - Daily Logs" / "2026-12-23.md"
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text("# Daily Log\n\n## Notes\n- Worked on JARVIS Week 3.\n", encoding="utf-8")

            # Search
            res = vault.search_notes("JARVIS Week 3")
            self.assertIn("01 - Daily Logs/2026-12-23.md", res)

            # Read (fuzzy name)
            read_out = vault.read_note("2026-12-23")
            self.assertIn("Worked on JARVIS Week 3.", read_out)

            # Append under existing heading
            upd = vault.append_note("01 - Daily Logs/2026-12-23.md", "Added Obsidian tools", heading="## Notes")
            self.assertIn("Updated Obsidian note", upd)
            self.assertIn("Added Obsidian tools", note.read_text(encoding="utf-8"))

            # Path traversal must be blocked
            self.assertIn("denied", vault.read_note("../../etc/passwd").lower())
            self.assertIn("blocked", vault.append_note("../../tmp/evil.md", "nope").lower())

            # OR-separated search terms should match notes
            or_res = vault.search_notes("birthday OR Week 3")
            self.assertIn("01 - Daily Logs/2026-12-23.md", or_res)

            # Duplicated heading inside content should be stripped cleanly
            vault.append_note("birthdays/biruk.md", "## Birth Day\nDecember 28", heading="## Birth Day")
            bd_text = (Path(tmp) / "birthdays" / "biruk.md").read_text(encoding="utf-8")
            self.assertEqual(bd_text.lower().count("## birth day"), 1)
            self.assertIn("December 28", bd_text)


if __name__ == "__main__":
    unittest.main()
