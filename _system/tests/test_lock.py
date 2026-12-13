from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / 'scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from store_common import EXIT_LOCKED, EXIT_OK, acquire_subproject_lock


class LockTests(unittest.TestCase):
    def _spawn_holder(self, sub_dir: Path) -> subprocess.Popen[str]:
        scripts_literal = repr(str(SCRIPTS_DIR))
        sub_literal = repr(str(sub_dir))
        holder_code = '\n'.join([
            'import sys',
            'import time',
            'from pathlib import Path',
            f'sys.path.insert(0, {scripts_literal})',
            'from store_common import acquire_subproject_lock',
            f'p = Path({sub_literal})',
            'with acquire_subproject_lock(p):',
            '    print("LOCKED", flush=True)',
            '    time.sleep(30)',
        ]) + '\n'
        proc = subprocess.Popen(
            [sys.executable, '-u', '-'],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
            errors='replace',
        )
        assert proc.stdin is not None
        proc.stdin.write(holder_code)
        proc.stdin.close()
        return proc

    def test_a14_holder_killed_then_held_by_child_process(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sub_dir = Path(tmp) / 'sub' / 'core'
            sub_dir.mkdir(parents=True, exist_ok=True)

            proc1 = self._spawn_holder(sub_dir)
            try:
                line1 = proc1.stdout.readline().strip() if proc1.stdout else ''
                err1 = proc1.stderr.read() if line1 != 'LOCKED' and proc1.stderr else ''
                self.assertEqual(line1, 'LOCKED', msg=f'stderr={err1}')
            finally:
                proc1.kill()
                proc1.wait(timeout=5)
                proc1.stdout.close()
                proc1.stderr.close()

            with acquire_subproject_lock(sub_dir, attempts=3, delay_sec=0.05):
                pass

            proc2 = self._spawn_holder(sub_dir)
            try:
                line2 = proc2.stdout.readline().strip() if proc2.stdout else ''
                err2 = proc2.stderr.read() if line2 != 'LOCKED' and proc2.stderr else ''
                self.assertEqual(line2, 'LOCKED', msg=f'stderr={err2}')
                t0 = time.monotonic()
                with self.assertRaises(TimeoutError):
                    with acquire_subproject_lock(sub_dir, attempts=2, delay_sec=0.05):
                        pass
                self.assertGreaterEqual(time.monotonic() - t0, 0.04)
                self.assertEqual(EXIT_LOCKED, 4)
                self.assertEqual(EXIT_OK, 0)
            finally:
                proc2.kill()
                proc2.wait(timeout=5)
                proc2.stdout.close()
                proc2.stderr.close()


if __name__ == '__main__':
    unittest.main()
