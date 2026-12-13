from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from store_common import compute_baseline_sha256, normalize_text, parse_frontmatter


class FrontmatterAndBaselineTests(unittest.TestCase):
    def test_valid_frontmatter_lists_and_quotes(self) -> None:
        raw = """---
type: task
description: "Тестовая задача"
status: draft
author: ai
serves: [G1, M1]
constraints:
  - I1
  - 'N3'
---
Тело задачи.
"""
        fm, body, err = parse_frontmatter(raw)
        self.assertIsNone(err)
        self.assertIsNotNone(fm)
        assert fm is not None
        self.assertEqual(fm["description"], "Тестовая задача")
        self.assertEqual(fm["serves"], ["G1", "M1"])
        self.assertEqual(fm["constraints"], ["I1", "N3"])
        self.assertIn("Тело задачи.", body)

    def test_missing_and_invalid_frontmatter_e01_e02_e03(self) -> None:
        _, _, err_no_open = parse_frontmatter("type: note\ndescription: x\nstatus: draft\nauthor: ai")
        self.assertTrue(err_no_open and err_no_open.startswith("E01"))

        _, _, err_dup = parse_frontmatter("---\ntype: note\ntype: note\ndescription: x\nstatus: draft\nauthor: ai\n---\n")
        self.assertTrue(err_dup and err_dup.startswith("E01"))

        _, _, err_empty = parse_frontmatter("---\ntype: note\ndescription:   \nstatus: draft\nauthor: ai\n---\n")
        self.assertTrue(err_empty and err_empty.startswith("E02"))

        _, _, err_bad_val = parse_frontmatter("---\ntype: unknown_type\ndescription: ok\nstatus: draft\nauthor: ai\n---\n")
        self.assertTrue(err_bad_val and err_bad_val.startswith("E03"))

    def test_crlf_and_bom_normalization(self) -> None:
        raw = "\ufeff---\r\ntype: note\r\ndescription: CRLF тест\r\nstatus: draft\r\nauthor: ai\r\n---\r\nСтрока 1\r\nСтрока 2\r\n"
        norm = normalize_text(raw)
        self.assertNotIn("\r", norm)
        self.assertFalse(norm.startswith("\ufeff"))
        fm, _, err = parse_frontmatter(raw)
        self.assertIsNone(err)
        self.assertEqual((fm or {}).get("description"), "CRLF тест")

    def test_baseline_sha256_deterministic_and_sensitive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "proj"
            bdir = pdir / "baseline"
            bdir.mkdir(parents=True)
            (bdir / "CHARTER.md").write_text("---\ntype: charter\ndescription: c\nstatus: draft\nauthor: human\n---\n- G1: цель\n", encoding="utf-8")
            (bdir / "ARCHITECTURE.md").write_text("---\ntype: note\ndescription: a\nstatus: draft\nauthor: ai\n---\n## Границы\n- границы\n", encoding="utf-8")
            h1 = compute_baseline_sha256(pdir)
            h2 = compute_baseline_sha256(pdir)
            self.assertEqual(h1, h2)
            (bdir / "CHARTER.md").write_text("---\ntype: charter\ndescription: c\nstatus: draft\nauthor: human\n---\n- G1: цель изменена\n", encoding="utf-8")
            h3 = compute_baseline_sha256(pdir)
            self.assertNotEqual(h1, h3)


if __name__ == "__main__":
    unittest.main()
