from __future__ import annotations

import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ctx
from store_common import EXIT_ERROR, EXIT_HASH, EXIT_LIMIT, EXIT_OK, compute_baseline_sha256


def _setup_project(vault: Path, with_baseline_hash: bool = False, big_state: bool = False) -> Path:
    pdir = vault / "30-projects" / "demo"
    (pdir / "baseline").mkdir(parents=True, exist_ok=True)
    (pdir / "shared" / "contracts").mkdir(parents=True, exist_ok=True)
    (pdir / "shared" / "requests").mkdir(parents=True, exist_ok=True)
    sdir = pdir / "sub" / "core"
    (sdir / "tasks").mkdir(parents=True, exist_ok=True)
    (sdir / "handoff").mkdir(parents=True, exist_ok=True)
    (sdir / "knowledge").mkdir(parents=True, exist_ok=True)

    (pdir / "baseline" / "CHARTER.md").write_text(
        "---\ntype: charter\ndescription: Линия\nstatus: draft\nauthor: human\n---\n"
        "## Цели\n- G1: быстрый контекст\n- M1: этап 1\n"
        "## Не-цели\n- N1: без БД\n## Инварианты\n- I1: детерминизм\n",
        encoding="utf-8",
    )
    (pdir / "baseline" / "ARCHITECTURE.md").write_text(
        "---\ntype: note\ndescription: Арх\nstatus: draft\nauthor: ai\n---\n"
        "## Границы\n- Только локальные файлы.\n",
        encoding="utf-8",
    )
    (pdir / "shared" / "contracts" / "api.md").write_text(
        "---\ntype: contract\ndescription: Контракт API\nstatus: draft\nauthor: ai\nversion: 1\nprovider: core\n---\n"
        "## Интерфейс\n- ok\n## Изменения\n- v1\n",
        encoding="utf-8",
    )
    (pdir / "shared" / "requests" / "REQ-0001-sync.md").write_text(
        "---\ntype: request\ndescription: Нужен экспорт\nstatus: draft\nauthor: ai\nfrom: core\nto: core\nstate: open\n---\n"
        "## Что нужно\n- экспорт\n## Зачем\n- тест\n## Ответ\n- нет\n",
        encoding="utf-8",
    )
    (sdir / "CARD.md").write_text(
        "---\ntype: card\ndescription: Карточка core\nstatus: draft\nauthor: ai\nrepo: .\nbranch: master\nprovides: [api]\nconsumes: [api@1]\n---\n"
        "## Назначение\n- Ядро\n## Наружу\n- api\n## Как проверить\n- unittest\n",
        encoding="utf-8",
    )
    state_body = (
        "## Фокус\n- Текущий этап\n## Сделано\n- каркас\n## Не проверено\n- нет\n"
        "## Открыто\n- нет\n## Следующий шаг\n- запуск тестов\n"
    )
    if big_state:
        state_body = "## Фокус\n" + ("Очень длинный текст состояния " * 450) + "\n"
    (sdir / "STATE.md").write_text(
        f"---\ntype: note\ndescription: Состояние\nstatus: draft\nauthor: ai\ncommit: не проверено\n---\n{state_body}",
        encoding="utf-8",
    )
    (sdir / "knowledge" / "notes.md").write_text(
        "---\ntype: note\ndescription: Заметка по ядру\nstatus: draft\nauthor: ai\n---\nДетали реализации.\n",
        encoding="utf-8",
    )
    (sdir / "tasks" / "T-001.md").write_text(
        "---\ntype: task\ndescription: Задача 1\nstatus: draft\nauthor: ai\nid: T-001\nstate: open\nowner:\nclaimed_at:\n"
        "serves: [G1, M1]\nconstraints: [I1, N1]\nread_if_needed:\n  - sub/core/knowledge/notes.md\ncheck: py -3.11 -m unittest\n---\n"
        "## Что сделать\n- Проверить пакет\n## Готово, когда\n- Пакет собран\n",
        encoding="utf-8",
    )
    (sdir / "handoff" / "T-001-20261213-100000.md").write_text(
        "---\ntype: handoff\ndescription: T-001, partial, шаг\nstatus: draft\nauthor: ai\ntask: T-001\nagent: gemini\nresult: partial\n"
        "baseline_version: 0\ncommit: не проверено\nstate_sha: \nstarted_at: 2026-12-13T10:00:00+00:00\n---\n"
        "## Сделано\n- шаг 1\n## Проверено\n- нет\n## Не проверено\n- нет\n## Отвергнутые варианты\n- нет\n"
        "## Сверка\n- I1: ok — проверено\n- N1: нужно решение — требуется проверка\n## Открыто\n- нет\n## Следующий шаг\n- шаг 2\n",
        encoding="utf-8",
    )

    sha = compute_baseline_sha256(pdir) if with_baseline_hash else ""
    ver = 1 if with_baseline_hash else 0
    (pdir / "project.json").write_text(
        json.dumps({"schema": 1, "project": "demo", "subprojects": ["core"], "baseline": {"version": ver, "sha256": sha}}),
        encoding="utf-8",
    )
    return pdir


class CtxTests(unittest.TestCase):
    def test_deterministic_package_and_a21_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            _setup_project(vault, with_baseline_hash=False)
            buf1 = io.StringIO()
            with mock.patch("sys.stdout", buf1), mock.patch("sys.stderr", io.StringIO()):
                rc1 = ctx.main(["--vault", str(vault), "demo/core", "T-001"])
            self.assertEqual(rc1, EXIT_OK)
            out1 = buf1.getvalue()
            self.assertLessEqual(len(out1), 8000)
            self.assertIn("ЛИНИЯ НЕ УТВЕРЖДЕНА", out1)
            self.assertIn("N1: нужно решение", out1)
            self.assertNotIn("I1: ok — проверено", out1)

            buf2 = io.StringIO()
            with mock.patch("sys.stdout", buf2), mock.patch("sys.stderr", io.StringIO()):
                rc2 = ctx.main(["--vault", str(vault), "demo/core", "T-001"])
            self.assertEqual(rc2, EXIT_OK)
            self.assertEqual(out1, buf2.getvalue())

    def test_a4_baseline_mismatch_returns_code_3_and_removes_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            pdir = _setup_project(vault, with_baseline_hash=True)
            with mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(ctx.main(["--vault", str(vault), "demo/core", "T-001"]), EXIT_OK)
            cache_file = vault / "_system" / "cache" / "demo__core.md"
            self.assertTrue(cache_file.exists())

            (pdir / "baseline" / "CHARTER.md").write_text(
                "---\ntype: charter\ndescription: Линия изменена\nstatus: draft\nauthor: human\n---\n## Цели\n- G1: другое\n",
                encoding="utf-8",
            )
            with mock.patch("sys.stderr", io.StringIO()):
                rc = ctx.main(["--vault", str(vault), "demo/core", "T-001"])
            self.assertEqual(rc, EXIT_HASH)
            self.assertFalse(cache_file.exists())

    def test_a5_limit_exceeded_returns_code_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            _setup_project(vault, with_baseline_hash=False, big_state=True)
            with mock.patch("sys.stderr", io.StringIO()):
                rc = ctx.main(["--vault", str(vault), "demo/core", "T-001"])
            self.assertEqual(rc, EXIT_LIMIT)
            self.assertFalse((vault / "_system" / "cache" / "demo__core.md").exists())

    def test_windows_subprocess_russian_stdout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            _setup_project(vault, with_baseline_hash=False)
            res = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "ctx.py"), "--vault", str(vault), "demo/core", "T-001"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(res.returncode, 0)
            self.assertIn("Генеральная линия", res.stdout)
            self.assertIn("быстрый контекст", res.stdout)


if __name__ == "__main__":
    unittest.main()
