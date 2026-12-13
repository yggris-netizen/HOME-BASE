"""Приёмочные сценарии ТЗ 1.2: коды lint, коды выхода, отказы и повторы task.py."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import zipfile

SYSTEM = Path(__file__).resolve().parents[1]
SCRIPTS = SYSTEM / "scripts"
HOOK = SYSTEM.parent / ".githooks" / "pre-commit"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import approve_baseline
import ctx
import task
from store_common import acquire_subproject_lock, scan_secret_lines

FAKE_KEY = "sk-" + "a1" * 15
SUB = "30-projects/demo/sub/core"


def fm(kind: str, extra: str = "", desc: str = "d", status: str = "draft") -> str:
    return f"---\ntype: {kind}\ndescription: {desc}\nstatus: {status}\nauthor: ai\n{extra}---\n"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def task_text(tid: str = "T-001", serves: str = "[G1, M1]", constraints: str = "[I1, N1]", state: str = "open") -> str:
    return fm("task", f"id: {tid}\nstate: {state}\nowner:\nclaimed_at:\nserves: {serves}\n"
                      f"constraints: {constraints}\ncheck: echo\n") + "## Что сделать\n- x\n"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.v = self.tmp / "vault"
        p = self.v / "30-projects/demo"
        write(p / "project.json", json.dumps({"schema": 1, "project": "demo", "subprojects": ["core"],
                                              "baseline": {"version": 0, "sha256": ""}}))
        write(p / "baseline/CHARTER.md", fm("charter") + "## Цели\n- G1: цель\n## Не-цели\n- N1: ТЕКСТ-ЗАПРЕТА\n"
              "## Инварианты\n- I1: ТЕКСТ-ИНВАРИАНТА\n## Этапы\n- M1: ТЕКСТ-ЭТАПА\n")
        write(p / "baseline/ARCHITECTURE.md", fm("note") + "## Границы\n- только файлы\n")
        write(self.v / SUB / "CARD.md", fm("card") + "## Назначение\n- ядро\n")
        write(self.v / SUB / "STATE.md", fm("note") + "## Фокус\n- старое\n")
        write(self.v / SUB / "tasks/T-001.md", task_text())

    def run_script(self, script: str, *args: str, stdin_data: bytes = b"") -> tuple[int, str, str]:
        r = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), "--vault", str(self.v), *args],
                           input=stdin_data, capture_output=True, timeout=120)
        return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")

    def call(self, module, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            code = module.main(["--vault", str(self.v), *args])
        return code, out.getvalue(), err.getvalue()

    def start(self, agent: str = "a", tid: str = "T-001") -> tuple[int, str, str]:
        return self.call(task, "start", "demo/core", tid, "--agent", agent)

    def finish(self, result: str, *extra: str) -> tuple[int, str, str]:
        return self.call(task, "finish", "demo/core", "T-001", "--result", result, *extra)

    def recover(self, result: str = "partial", agent: str = "b", reason: str = "обрыв") -> tuple[int, str, str]:
        return self.call(task, "recover", "demo/core", "T-001", "--result", result, "--agent", agent,
                         "--reason", reason)

    def handoff(self) -> Path:
        found = [p for p in (self.v / SUB / "handoff").glob("*.md")
                 if "result: in_progress" in p.read_text(encoding="utf-8")]
        self.assertEqual(len(found), 1)
        return found[0]

    def fill(self, verdict: str = "ok — тест", checked: str = "- тесты", opened: str = "- нет",
             change_state: bool = True) -> Path:
        h = self.handoff()
        head = h.read_text(encoding="utf-8").split("## Сделано")[0]
        write(h, head + f"## Сделано\n- x\n## Проверено\n{checked}\n## Не проверено\n- нет\n"
                        f"## Отвергнутые варианты\n- нет\n## Сверка\n- I1: {verdict}\n- N1: {verdict}\n"
                        f"## Открыто\n{opened}\n## Следующий шаг\n- ДАЛЬШЕ\n")
        if change_state:
            state = self.v / SUB / "STATE.md"
            write(state, state.read_text(encoding="utf-8") + "- новое\n")
        return h

    def snapshot(self) -> dict[str, bytes]:
        return {p.relative_to(self.v).as_posix(): p.read_bytes()
                for p in sorted((self.v / "30-projects").rglob("*")) if p.is_file() and p.name != ".lock"}

    def task_field(self, key: str) -> str:
        for line in (self.v / SUB / "tasks/T-001.md").read_text(encoding="utf-8").split("\n"):
            if line.startswith(f"{key}:"):
                return line.partition(":")[2].strip()
        return ""


class FinishTests(Base):
    def test_k2_state_must_change(self) -> None:
        self.start()
        self.fill(change_state=False)
        before = self.snapshot()
        self.assertEqual(self.finish("done")[0], 1)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.finish("done", "--state-unchanged")[0], 0)

    def test_k2_changed_state_is_accepted(self) -> None:
        self.start()
        self.fill()
        self.assertEqual(self.finish("done")[0], 0)
        self.assertEqual(self.task_field("state"), "done")

    def test_k3_word_net_is_a_valid_section(self) -> None:
        self.start()
        self.fill(opened="- нет")
        self.assertEqual(self.finish("done")[0], 0)

    def test_empty_section_is_refused(self) -> None:
        self.start()
        self.fill(opened="")
        self.assertEqual(self.finish("partial")[0], 1)

    def test_k4_only_exact_ok_closes_as_done(self) -> None:
        self.start()
        for verdict in ("не ok — сломано", "отклонение — ok частично", "нужно решение — broken token", "ok", "ok — нет"):
            self.fill(verdict)
            self.assertEqual(self.finish("done")[0], 1, verdict)
        self.fill("ok — тест", checked="- нет")
        self.assertEqual(self.finish("done")[0], 1)

    def test_missing_verdict_is_refused(self) -> None:
        self.start()
        h = self.fill()
        write(h, h.read_text(encoding="utf-8").replace("- N1: ok — тест\n", ""))
        self.assertEqual(self.finish("partial")[0], 1)

    def test_s2_repeat_after_second_cycle(self) -> None:
        self.start()
        self.fill()
        self.assertEqual(self.finish("partial")[0], 0)
        self.assertEqual(self.finish("partial")[0], 0)
        self.assertEqual(self.start("c")[0], 0)
        self.fill()
        self.assertEqual(self.finish("done")[0], 0)
        before = self.snapshot()
        self.assertEqual(self.finish("done")[0], 0)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.finish("partial")[0], 1)


class StartRecoverTests(Base):
    def test_a6_second_task(self) -> None:
        write(self.v / SUB / "tasks/T-002.md", task_text("T-002"))
        self.start()
        before = self.snapshot()
        self.assertEqual(self.start("b", "T-002")[0], 1)
        self.assertEqual(before, self.snapshot())

    def test_s9_claimed_task_cannot_be_started_again(self) -> None:
        self.start()
        before = self.snapshot()
        self.assertEqual(self.start()[0], 1)
        self.assertEqual(before, self.snapshot())

    def test_s8_newlines_are_refused(self) -> None:
        self.assertEqual(self.start("a\nresult: done")[0], 1)
        self.start()
        before = self.snapshot()
        self.assertEqual(self.recover(reason="x\n## Сверка")[0], 1)
        self.assertEqual(before, self.snapshot())

    def test_start_writes_baseline_version(self) -> None:
        pj = self.v / "30-projects/demo/project.json"
        data = json.loads(pj.read_text(encoding="utf-8"))
        data["baseline"]["version"] = 3
        write(pj, json.dumps(data))
        self.start()
        self.assertIn("baseline_version: 3", self.handoff().read_text(encoding="utf-8"))

    def _interrupt(self, argv: list[str], after: int) -> None:
        original, calls = task.atomic_write_text, {"n": 0}

        def failing(path, content, encoding="utf-8"):
            calls["n"] += 1
            if calls["n"] > after:
                raise OSError("обрыв")
            original(path, content, encoding=encoding)

        with mock.patch.object(task, "atomic_write_text", side_effect=failing), self.assertRaises(OSError):
            self.call(task, *argv)

    def test_a13_interrupted_start(self) -> None:
        self._interrupt(["start", "demo/core", "T-001", "--agent", "a"], 1)
        self.assertEqual(self.task_field("state"), "open")
        self.assertEqual(self.start("zzz")[0], 1)
        self.assertEqual(self.start()[0], 0)
        self.assertEqual(self.task_field("state"), "claimed")

    def test_a13_interrupted_finish_every_step(self) -> None:
        for after in (1, 2):
            with self.subTest(after=after):
                shutil.rmtree(self.v)
                self.setUp()
                self.start()
                self.fill()
                self._interrupt(["finish", "demo/core", "T-001", "--result", "done"], after)
                self.assertEqual(self.task_field("state"), "claimed")
                self.assertEqual(self.finish("done")[0], 0)
                self.assertEqual(self.task_field("state"), "done")

    def test_a13_interrupted_recover(self) -> None:
        self.start()
        self._interrupt(["recover", "demo/core", "T-001", "--result", "partial", "--agent", "b", "--reason", "r"], 1)
        self.assertEqual(self.recover("blocked")[0], 1)
        self.assertEqual(self.recover("partial")[0], 0)
        self.assertEqual(self.task_field("state"), "open")

    def test_a15_recover(self) -> None:
        self.start()
        args = [sys.executable, "-B", str(SCRIPTS / "task.py"), "--vault", str(self.v), "recover", "demo/core",
                "T-001", "--result", "partial", "--agent", "b", "--reason", "r"]
        procs = [subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(2)]
        self.assertEqual([p.wait(timeout=60) for p in procs], [0, 0])
        text = next((self.v / SUB / "handoff").glob("*.md")).read_text(encoding="utf-8")
        self.assertEqual(text.count("## Восстановление"), 1)
        self.assertEqual(self.recover("blocked")[0], 1)

    def test_recover_refusals(self) -> None:
        self.assertEqual(self.recover()[0], 1)
        self.start()
        before = self.snapshot()
        self.assertEqual(self.recover(reason="r" * 201)[0], 1)
        self.assertEqual(self.recover(agent="b" * 200, reason="r" * 150)[0], 1)
        self.assertEqual(before, self.snapshot())


class LockTests(Base):
    def test_a12_concurrent_start(self) -> None:
        for _ in range(20):
            shutil.rmtree(self.v)
            self.setUp()
            procs = [subprocess.Popen([sys.executable, "-B", str(SCRIPTS / "task.py"), "--vault", str(self.v),
                                       "start", "demo/core", "T-001", "--agent", name],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for name in "ab"]
            codes = [p.wait(timeout=60) for p in procs]
            self.assertEqual(codes.count(0), 1, codes)

    def test_a14_and_a16_live_holder_gives_code_4(self) -> None:
        with acquire_subproject_lock(self.v / SUB):
            self.assertEqual(self.run_script("task.py", "start", "demo/core", "T-001", "--agent", "a")[0], 4)
            self.assertEqual(self.run_script("ctx.py", "demo/core")[0], 4)

    def test_a14_killed_holder_releases_lock(self) -> None:
        code = ("import sys,time; sys.path.insert(0, sys.argv[1]); from pathlib import Path; "
                "from store_common import acquire_subproject_lock as L\n"
                "with L(Path(sys.argv[2])):\n print('held', flush=True); time.sleep(60)")
        proc = subprocess.Popen([sys.executable, "-B", "-c", code, str(SCRIPTS), str(self.v / SUB)],
                                stdout=subprocess.PIPE)
        try:
            self.assertEqual(proc.stdout.readline().strip(), b"held")
        finally:
            proc.kill()
            proc.wait(timeout=30)
            proc.stdout.close()
        time.sleep(0.2)
        self.assertEqual(self.run_script("task.py", "start", "demo/core", "T-001", "--agent", "a")[0], 0)


class PackTests(Base):
    def test_s1_constraint_texts(self) -> None:
        code, out, _ = self.call(ctx, "demo/core", "T-001")
        self.assertEqual(code, 0)
        for text in ("ТЕКСТ-ЗАПРЕТА", "ТЕКСТ-ИНВАРИАНТА", "ТЕКСТ-ЭТАПА"):
            self.assertIn(text, out)

    def test_a21_only_ok_verdicts_and_net_are_hidden(self) -> None:
        self.start()
        h = self.fill()
        write(h, h.read_text(encoding="utf-8").replace("- N1: ok — тест", "- N1: нужно решение — сломан hook token"))
        out = self.call(ctx, "demo/core", "T-001")[1]
        self.assertIn("сломан hook token", out)
        self.assertNotIn("I1: ok", out)
        self.assertNotIn("- нет", out)

    def test_request_shows_sender(self) -> None:
        write(self.v / "30-projects/demo/shared/requests/REQ-0001-x.md",
              fm("request", "from: web\nto: core\nstate: open\n", desc="нужен экспорт"))
        self.assertIn("REQ-0001-x от web, ждёт ответа: нужен экспорт", self.call(ctx, "demo/core")[1])

    def test_finished_handoff_is_marked_as_past(self) -> None:
        self.start()
        self.assertNotIn("прошлой сессии", self.call(ctx, "demo/core", "T-001")[1])
        self.fill()
        self.finish("partial")
        self.assertIn("прошлой сессии", self.call(ctx, "demo/core", "T-001")[1])

    def test_a3_deterministic(self) -> None:
        self.start()
        first = self.run_script("ctx.py", "demo/core", "T-001")
        self.assertEqual(first, self.run_script("ctx.py", "demo/core", "T-001"))
        self.assertEqual(first[0], 0)

    def test_a5_guides_and_hard_limit(self) -> None:
        state = self.v / SUB / "STATE.md"
        write(state, fm("note") + "## Фокус\n" + "- длинно\n" * 300)
        code, _, err = self.call(ctx, "demo/core")
        self.assertEqual(code, 0)
        self.assertIn("раздел 6", err)
        self.assertIn("E07", self.run_script("lint.py")[1])
        write(state, fm("note") + "## Фокус\n" + "- длинно\n" * 2000)
        self.assertEqual(self.call(ctx, "demo/core")[0], 2)
        self.assertFalse((self.v / "_system/cache/demo__core.md").exists())

    def test_missing_charter_is_an_error(self) -> None:
        (self.v / "30-projects/demo/baseline/CHARTER.md").unlink()
        self.assertEqual(self.call(ctx, "demo/core")[0], 1)

    def test_k1_approve_then_change_charter(self) -> None:
        with mock.patch("sys.stdin") as stdin, mock.patch("builtins.input", return_value="demo"):
            stdin.isatty.return_value = True
            self.assertEqual(self.call(approve_baseline, "demo")[0], 0)
        self.assertEqual(self.call(ctx, "demo/core")[0], 0)
        charter = self.v / "30-projects/demo/baseline/CHARTER.md"
        write(charter, charter.read_text(encoding="utf-8") + "- G2: новая цель\n")
        self.assertEqual(self.call(ctx, "demo/core")[0], 3)
        self.assertIn("E06", self.run_script("lint.py")[1])

    def test_approve_without_terminal(self) -> None:
        pjson = self.v / "30-projects/demo/project.json"
        before = pjson.read_bytes()
        self.assertEqual(self.run_script("approve_baseline.py", "demo", stdin_data=b"demo\n")[0], 1)
        self.assertEqual(before, pjson.read_bytes())


class LintTests(Base):
    def lint(self) -> tuple[int, str]:
        code, out, err = self.run_script("lint.py")
        self.assertNotIn("Traceback", err)
        return code, out

    def expect(self, code_name: str, rel: str, text: str) -> None:
        write(self.v / rel, text)
        self.assertIn(code_name, self.lint()[1], f"{code_name} для {rel}: {text!r}")
        (self.v / rel).unlink()

    def test_clean_vault(self) -> None:
        self.assertEqual(self.lint(), (0, mock.ANY))

    def test_frontmatter_link_and_text_codes(self) -> None:
        self.expect("E01", "inbox/a.md", "без frontmatter\n")
        self.expect("E01", "inbox/a.md", fm("note", "type: note\n"))
        self.expect("E02", "inbox/a.md", fm("note", desc=""))
        self.expect("E02", "inbox/a.md", "---\ntype: note\nstatus: draft\nauthor: ai\n---\n")
        self.expect("E03", "inbox/a.md", fm("note", status="maybe"))
        self.expect("E04", "inbox/a.md", fm("note") + "[[нет-такой]]\n")
        self.expect("E11", "inbox/a.md", fm("note") + "слово\tслово\n")
        self.expect("E11", "inbox/a.md", fm("note") + "путь `\x000-context`\n")
        write(self.v / "20-maps/a.md", fm("map"))
        self.expect("E05", "inbox/a.md", fm("note") + "[[a]]\n")

    def test_allowed_text(self) -> None:
        write(self.v / "30-projects/Demo-Docs/README.md", fm("note"))
        write(self.v / "inbox/a.md", fm("note", "review: false\n") + "[[30-projects/demo-docs/readme|x]] [[#тут]]\n"
              "- список\n\t- вложенный\n`[[нет]]`\n")
        self.assertEqual(self.lint()[0], 0, self.lint()[1])

    def test_non_utf8_is_reported(self) -> None:
        (self.v / "inbox").mkdir(exist_ok=True)
        (self.v / "inbox/a.md").write_bytes("привет".encode("cp1251"))
        code, out = self.lint()
        self.assertEqual(code, 1)
        self.assertIn("E01", out)

    def test_project_codes(self) -> None:
        self.expect("E06", "30-projects/demo/baseline/x.txt", "x")
        self.expect("E07", "inbox/../AGENTS.md", "x" * 5001)
        self.expect("E07", "00-context/STATE.md", fm("note") + "x\n" * 30)
        self.expect("E08", f"{SUB}/tasks/T-009.md", task_text("T-009", serves="[G9]"))
        self.expect("E03", f"{SUB}/tasks/T-009.md", task_text("T-009", serves="[I1]"))
        self.expect("E09", f"{SUB}/tasks/T-009.md", task_text("T-009", state="done"))
        self.expect("E12", "30-projects/demo/shared/contracts/api.md", fm("contract", "version: 1\nprovider: core\n"))
        self.expect("E12", "30-projects/demo/shared/requests/REQ-0001-x.md",
                    fm("request", "from: core\nto: ghost\nstate: open\n"))

    def test_claim_codes(self) -> None:
        write(self.v / SUB / "tasks/T-001.md", task_text(state="claimed"))
        self.assertIn("E15", self.lint()[1])
        write(self.v / SUB / "tasks/T-002.md", task_text("T-002", state="claimed"))
        self.assertIn("E10", self.lint()[1])

    def test_s6_project_json(self) -> None:
        for data in ("{", {"id": "demo", "subprojects": ["core"], "baseline": {"version": 0, "sha256": ""}},
                     {"schema": 1, "project": "demo", "subprojects": [], "baseline": {"version": 0, "sha256": ""}},
                     {"schema": 1, "project": "demo", "subprojects": ["core"], "baseline": {"version": "x"}}):
            write(self.v / "30-projects/demo/project.json", data if isinstance(data, str) else json.dumps(data))
            self.assertIn("E13", self.lint()[1], data)

    def test_warnings(self) -> None:
        write(self.v / "10-notes/n.md", fm("note", "review: 2000-01-01\n"))
        write(self.v / "30-projects/demo/shared/contracts/api.md", fm("contract", "version: 2\nprovider: core\n"))
        write(self.v / SUB / "CARD.md", fm("card", "provides: [api]\nconsumes: [api@1]\n"))
        write(self.v / SUB / "STATE.md", fm("note", "commit: 1234567\n"))
        write(self.v / SUB / "tasks/T-001.md", task_text().replace("state: open", "state: claimed")
              .replace("claimed_at:", "claimed_at: 2000-01-01T00:00:00Z"))
        out = self.lint()[1]
        for code in ("W01", "W02", "W03", "W04", "W05"):
            self.assertIn(code, out)

    def test_secrets_in_non_ascii_names(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.v)], check=True)
        self.expect("E14", "inbox/ключи.txt", FAKE_KEY)

    def test_prefixed_variable_names_are_secrets(self) -> None:
        self.assertTrue(scan_secret_lines("GROQ_API_KEY=" + "abcd1234" * 3))
        self.assertFalse(scan_secret_lines("API_KEY=your_key_goes_here_now # v2"))

    def test_a17_link_outside(self) -> None:
        outside = self.tmp / "outside"
        outside.mkdir()
        write(outside / "secret.md", "без frontmatter " + FAKE_KEY)
        link = self.v / "inbox/out"
        link.parent.mkdir(exist_ok=True)
        try:
            os.symlink(outside, link, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
        self.addCleanup(lambda: os.rmdir(link) if os.name == "nt" else link.unlink())
        out = self.lint()[1]
        self.assertIn("E16", out)
        self.assertNotIn("E14", out)
        self.assertNotIn("secret.md", out)


class GitTests(Base):
    def setUp(self) -> None:
        super().setUp()
        write(self.v / ".gitignore", "_private/\n.env\n.env.*\n!.env.example\n_system/cache/\n__pycache__/\n.lock\n")

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        base = ["git", "-C", str(self.v), "-c", "user.email=t@t", "-c", "user.name=t", "-c", "core.autocrlf=false"]
        return subprocess.run(base + list(args), check=check, capture_output=True)

    def commit(self) -> None:
        if not (self.v / ".git").exists():
            self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "x", "--allow-empty")

    def release(self) -> tuple[int, str, list[str]]:
        out = self.tmp / "release.zip"
        out.unlink(missing_ok=True)
        code, _, err = self.run_script("release.py", "--out", str(out))
        names: list[str] = []
        if out.exists():
            with zipfile.ZipFile(out) as zf:
                names = zf.namelist()
        return code, err, names

    def test_a8_hook_blocks_broken_link(self) -> None:
        shutil.copytree(SCRIPTS, self.v / "_system/scripts", ignore=shutil.ignore_patterns("__pycache__"))
        (self.v / ".githooks").mkdir()
        shutil.copy(HOOK, self.v / ".githooks/pre-commit")
        os.chmod(self.v / ".githooks/pre-commit", 0o755)
        self.commit()
        self.git("config", "core.hooksPath", ".githooks")
        write(self.v / "inbox/a.md", fm("note") + "[[нет-такой]]\n")
        self.git("add", "-A")
        self.assertNotEqual(self.git("commit", "-qm", "bad", check=False).returncode, 0)
        write(self.v / "inbox/a.md", fm("note"))
        self.git("add", "-A")
        self.assertEqual(self.git("commit", "-qm", "good", check=False).returncode, 0)

    def test_a19_release_skips_forbidden(self) -> None:
        write(self.v / ".env.local", "API_KEY=" + "abcd1234" * 3)
        write(self.v / "_private/k.txt", FAKE_KEY)
        write(self.v / ".env.example", "API_KEY=<key>\n")
        self.commit()
        code, err, names = self.release()
        self.assertEqual(code, 0, err)
        self.assertIn(".env.example", names)
        self.assertFalse([n for n in names if n.startswith(("_private", ".env.local", "_system/cache"))])
        self.assertEqual(self.run_script("lint.py")[1].count("E14"), 0)

    def test_a20_secret_only_in_history_with_non_utf8_bytes(self) -> None:
        write(self.v / "inbox/k.txt", "И\n" + FAKE_KEY)
        (self.v / "inbox/b.txt").write_bytes(b"\x98\xff raw\n")
        self.commit()
        (self.v / "inbox/k.txt").unlink()
        self.commit()
        code, err, names = self.release()
        self.assertEqual((code, names), (1, []))
        self.assertIn("inbox/k.txt", err)
        self.assertNotIn(FAKE_KEY, err)

    def test_a20_token_in_remote_url(self) -> None:
        self.commit()
        self.git("remote", "add", "origin", "https://user:tok123456@example.com/r.git")
        code, err, names = self.release()
        self.assertEqual((code, names), (1, []))
        self.assertNotIn("tok123456", err)

    def test_release_fails_closed_without_git(self) -> None:
        code, _, names = self.release()
        self.assertEqual((code, names), (1, []))


if __name__ == "__main__":
    unittest.main()
