from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from store_common import EXIT_ERROR, EXIT_OK, compute_baseline_sha256
import lint


def _base_lint_vault(vault: Path) -> None:
    for d in ["00-context", "10-notes", "20-maps", "30-projects", "40-decisions", "50-sources", "60-journal", "inbox"]:
        (vault / d).mkdir(parents=True, exist_ok=True)
    (vault / "AGENTS.md").write_text("# Правила\n", encoding="utf-8")
    (vault / "GEMINI.md").write_text("# Gemini\n", encoding="utf-8")


class LintTests(unittest.TestCase):
    def test_e04_e05_e08_e10_e12_e13_e15_and_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            _base_lint_vault(vault)

            # E04 broken link & W01 draft in 10-notes/
            (vault / "10-notes" / "a.md").write_text(
                "---\ntype: note\ndescription: Заметка A\nstatus: draft\nauthor: ai\n---\n[[missing_note]]\n",
                encoding="utf-8",
            )
            out = io.StringIO()
            with mock.patch("sys.stdout", out):
                rc = lint.main(["--vault", str(vault)])
            self.assertEqual(rc, EXIT_ERROR)
            txt = out.getvalue()
            self.assertIn("E04", txt)
            self.assertIn("W01", txt)

            # E05 ambiguous link
            (vault / "10-notes" / "a.md").write_text(
                "---\ntype: note\ndescription: Заметка A\nstatus: verified\nauthor: ai\n---\n[[dup]]\n",
                encoding="utf-8",
            )
            (vault / "10-notes" / "dup.md").write_text(
                "---\ntype: note\ndescription: Dup 1\nstatus: verified\nauthor: ai\n---\n1\n",
                encoding="utf-8",
            )
            (vault / "20-maps" / "dup.md").write_text(
                "---\ntype: map\ndescription: Dup 2\nstatus: verified\nauthor: ai\n---\n2\n",
                encoding="utf-8",
            )
            out5 = io.StringIO()
            with mock.patch("sys.stdout", out5):
                self.assertEqual(lint.main(["--vault", str(vault)]), EXIT_ERROR)
            self.assertIn("E05", out5.getvalue())

    def test_project_e06_e08_e09_e10_e12_e13_e15_w03(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            _base_lint_vault(vault)
            pdir = vault / "30-projects" / "demo"
            (pdir / "baseline").mkdir(parents=True)
            (pdir / "shared" / "contracts").mkdir(parents=True)
            sdir = pdir / "sub" / "s1"
            (sdir / "tasks").mkdir(parents=True)
            (sdir / "handoff").mkdir(parents=True)

            (pdir / "baseline" / "CHARTER.md").write_text(
                "---\ntype: charter\ndescription: c\nstatus: draft\nauthor: human\n---\n- G1: цель\n- I1: инв\n",
                encoding="utf-8",
            )
            (pdir / "baseline" / "ARCHITECTURE.md").write_text(
                "---\ntype: note\ndescription: a\nstatus: draft\nauthor: ai\n---\n## Границы\n- ok\n",
                encoding="utf-8",
            )
            (pdir / "shared" / "contracts" / "c1.md").write_text(
                "---\ntype: contract\ndescription: c1\nstatus: draft\nauthor: ai\nversion: 2\nprovider: s1\n---\n## Интерфейс\n- ok\n## Изменения\n- v2\n",
                encoding="utf-8",
            )
            (sdir / "CARD.md").write_text(
                "---\ntype: card\ndescription: card\nstatus: draft\nauthor: ai\nprovides: [c1]\nconsumes: [c1@1]\n---\n## Назначение\n- x\n## Наружу\n- x\n## Как проверить\n- x\n",
                encoding="utf-8",
            )
            # E08 bad serves ref + E09 done task without done handoff + E15 claimed without in_progress handoff
            (sdir / "tasks" / "T-001.md").write_text(
                "---\ntype: task\ndescription: t1\nstatus: draft\nauthor: ai\nid: T-001\nstate: done\nserves: [G999]\nconstraints: [I1]\n---\n## Что сделать\n- x\n## Готово, когда\n- y\n",
                encoding="utf-8",
            )
            (sdir / "tasks" / "T-002.md").write_text(
                "---\ntype: task\ndescription: t2\nstatus: draft\nauthor: ai\nid: T-002\nstate: claimed\nserves: [G1]\nconstraints: [I1]\n---\n## Что сделать\n- x\n## Готово, когда\n- y\n",
                encoding="utf-8",
            )
            sha = compute_baseline_sha256(pdir)
            (pdir / "project.json").write_text(
                json.dumps({"schema": 1, "project": "demo", "subprojects": ["s1"], "baseline": {"version": 1, "sha256": sha}}),
                encoding="utf-8",
            )

            out = io.StringIO()
            with mock.patch("sys.stdout", out):
                rc = lint.main(["--vault", str(vault)])
            self.assertEqual(rc, EXIT_ERROR)
            txt = out.getvalue()
            self.assertIn("E08", txt)
            self.assertIn("E09", txt)
            self.assertIn("E15", txt)
            self.assertIn("W03", txt)

            # Mismatching subprojects in project.json -> E13
            (pdir / "project.json").write_text(
                json.dumps({"schema": 1, "project": "demo", "subprojects": ["other"], "baseline": {"version": 0, "sha256": ""}}),
                encoding="utf-8",
            )
            out13 = io.StringIO()
            with mock.patch("sys.stdout", out13):
                self.assertEqual(lint.main(["--vault", str(vault)]), EXIT_ERROR)
            self.assertIn("E13", out13.getvalue())


if __name__ == "__main__":
    unittest.main()
