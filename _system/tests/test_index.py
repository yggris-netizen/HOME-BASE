from __future__ import annotations

import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from store_common import EXIT_OK
import build_index


class IndexTests(unittest.TestCase):
    def test_excludes_tasks_handoff_sub_history_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            (vault / "00-context").mkdir(parents=True)
            (vault / "10-notes").mkdir(parents=True)
            (vault / "30-projects" / "p" / "sub" / "s" / "tasks").mkdir(parents=True)
            (vault / "30-projects" / "p" / "sub" / "s" / "handoff").mkdir(parents=True)

            (vault / "10-notes" / "keep.md").write_text(
                "---\ntype: note\ndescription: Нужная заметка\nstatus: verified\nauthor: human\n---\nТекст\n",
                encoding="utf-8",
            )
            (vault / "30-projects" / "p" / "sub" / "s" / "HISTORY.md").write_text(
                "---\ntype: note\ndescription: История подпроекта\nstatus: draft\nauthor: ai\n---\nЛог\n",
                encoding="utf-8",
            )
            (vault / "30-projects" / "p" / "sub" / "s" / "tasks" / "T-001.md").write_text(
                "---\ntype: task\ndescription: Задача\nstatus: draft\nauthor: ai\n---\nДело\n",
                encoding="utf-8",
            )

            with mock.patch("sys.stdout", io.StringIO()):
                self.assertEqual(build_index.main(["--vault", str(vault)]), EXIT_OK)
            idx_path = vault / "00-context" / "INDEX.md"
            content1 = idx_path.read_text(encoding="utf-8")
            self.assertIn("10-notes/keep.md", content1)
            self.assertNotIn("HISTORY.md", content1)
            self.assertNotIn("T-001.md", content1)

            out2 = io.StringIO()
            with mock.patch("sys.stdout", out2):
                self.assertEqual(build_index.main(["--vault", str(vault)]), EXIT_OK)
            self.assertIn("без изменений", out2.getvalue())


if __name__ == "__main__":
    unittest.main()
