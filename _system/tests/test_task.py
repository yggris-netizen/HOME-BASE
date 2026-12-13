from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / 'scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from store_common import EXIT_ERROR, EXIT_OK, parse_frontmatter, sha256_text
import task


def _init_task_vault(vault: Path) -> Path:
    sdir = vault / '30-projects' / 'demo' / 'sub' / 'core'
    (sdir / 'tasks').mkdir(parents=True, exist_ok=True)
    (sdir / 'handoff').mkdir(parents=True, exist_ok=True)
    (vault / '30-projects' / 'demo' / 'project.json').write_text(
        json.dumps({'schema': 1, 'project': 'demo', 'subprojects': ['core'], 'baseline': {'version': 0, 'sha256': ''}}),
        encoding='utf-8',
    )
    (sdir / 'STATE.md').write_text(
        '\n'.join([
            '---',
            'type: note',
            'description: State',
            'status: draft',
            'author: ai',
            'commit: не проверено',
            '---',
            '## Фокус',
            '- тест',
        ]) + '\n',
        encoding='utf-8',
    )
    for tid, title in [('T-001', 'Задача 1'), ('T-002', 'Задача 2')]:
        (sdir / 'tasks' / f'{tid}.md').write_text(
            '\n'.join([
                '---',
                'type: task',
                f'description: {title}',
                'status: draft',
                'author: ai',
                f'id: {tid}',
                'state: open',
                'owner:',
                'claimed_at:',
                'serves: [G1]',
                'constraints: [I1]',
                'read_if_needed: []',
                'check: true',
                '---',
                '## Что сделать',
                '- дело',
                '## Готово, когда',
                '- готово',
            ]) + '\n',
            encoding='utf-8',
        )
    return sdir


def _make_handoff_text(state_digest: str, verdict_line: str, unverified_line: str) -> str:
    return '\n'.join([
        '---',
        'type: handoff',
        'description: T-001, in_progress, work',
        'status: draft',
        'author: ai',
        'task: T-001',
        'agent: gemini',
        'result: in_progress',
        'baseline_version: 0',
        'commit: не проверено',
        f'state_sha: {state_digest}',
        'started_at: 2026-12-13T10:00:00+00:00',
        '---',
        '## Сделано',
        '- сделано',
        '## Проверено',
        '- проверка выполнена',
        '## Не проверено',
        f'не проверено: {unverified_line}',
        '## Отвергнутые варианты',
        '- отклонено: нет',
        '## Сверка',
        verdict_line,
        '## Открыто',
        '- открыто: нет',
        '## Следующий шаг',
        '- завершить',
    ]) + '\n'


class TaskWorkflowTests(unittest.TestCase):
    def test_start_a6_conflict_finish_a7_and_repeats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            sdir = _init_task_vault(vault)

            out = io.StringIO()
            with mock.patch('sys.stdout', out):
                self.assertEqual(task.main(['--vault', str(vault), 'start', 'demo/core', 'T-001', '--agent', 'gemini']), EXIT_OK)

            t2_before = (sdir / 'tasks' / 'T-002.md').read_text(encoding='utf-8')
            with mock.patch('sys.stderr', io.StringIO()):
                self.assertEqual(task.main(['--vault', str(vault), 'start', 'demo/core', 'T-002', '--agent', 'gemini']), EXIT_ERROR)
            self.assertEqual(t2_before, (sdir / 'tasks' / 'T-002.md').read_text(encoding='utf-8'))

            ho_files = list((sdir / 'handoff').glob('*.md'))
            self.assertEqual(len(ho_files), 1)
            ho_path = ho_files[0]
            state_digest = sha256_text((sdir / 'STATE.md').read_text(encoding='utf-8'))

            ho_path.write_text(
                _make_handoff_text(state_digest, '- нет', '- нет'),
                encoding='utf-8',
            )
            with mock.patch('sys.stderr', io.StringIO()):
                self.assertEqual(task.main(['--vault', str(vault), 'finish', 'demo/core', 'T-001', '--result', 'done']), EXIT_ERROR)

            ho_path.write_text(
                _make_handoff_text(state_digest, '- I1: ok — проверено', '- нет'),
                encoding='utf-8',
            )
            (sdir / 'STATE.md').write_text(
                '\n'.join([
                    '---',
                    'type: note',
                    'description: State changed',
                    'status: draft',
                    'author: ai',
                    'commit: не проверено',
                    '---',
                    '## Фокус',
                    '- новый фокус',
                ]) + '\n',
                encoding='utf-8',
            )
            with mock.patch('sys.stderr', io.StringIO()):
                self.assertEqual(task.main(['--vault', str(vault), 'finish', 'demo/core', 'T-001', '--result', 'done']), EXIT_ERROR)

            with mock.patch('sys.stdout', io.StringIO()):
                self.assertEqual(
                    task.main(['--vault', str(vault), 'finish', 'demo/core', 'T-001', '--result', 'done', '--state-unchanged']),
                    EXIT_OK,
                )
                self.assertEqual(
                    task.main(['--vault', str(vault), 'finish', 'demo/core', 'T-001', '--result', 'done', '--state-unchanged']),
                    EXIT_OK,
                )
            tfm, _, _ = parse_frontmatter((sdir / 'tasks' / 'T-001.md').read_text(encoding='utf-8'))
            self.assertEqual((tfm or {}).get('state'), 'done')

    def test_a13_interrupted_write_and_recover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            sdir = _init_task_vault(vault)
            with mock.patch('sys.stdout', io.StringIO()):
                self.assertEqual(task.main(['--vault', str(vault), 'start', 'demo/core', 'T-001', '--agent', 'gemini']), EXIT_OK)

            orig_write = task.atomic_write_text
            calls = {'n': 0}

            def _fail_on_third(path: Path, content: str, encoding: str = 'utf-8') -> None:
                calls['n'] += 1
                if calls['n'] == 3:
                    raise OSError('simulated write interruption')
                orig_write(path, content, encoding=encoding)

            ho_path = list((sdir / 'handoff').glob('*.md'))[0]
            state_digest = sha256_text((sdir / 'STATE.md').read_text(encoding='utf-8'))
            ho_path.write_text(
                _make_handoff_text(state_digest, '- I1: нужно решение — отложено', '- проверка не завершена'),
                encoding='utf-8',
            )
            with mock.patch.object(task, 'atomic_write_text', side_effect=_fail_on_third):
                with self.assertRaises(OSError):
                    task.main(['--vault', str(vault), 'finish', 'demo/core', 'T-001', '--result', 'partial'])

            with mock.patch('sys.stdout', io.StringIO()):
                self.assertEqual(
                    task.main([
                        '--vault', str(vault), 'recover', 'demo/core', 'T-001',
                        '--result', 'partial', '--agent', 'gemini', '--reason', 'обрыв записи',
                    ]),
                    EXIT_OK,
                )
                self.assertEqual(
                    task.main([
                        '--vault', str(vault), 'recover', 'demo/core', 'T-001',
                        '--result', 'partial', '--agent', 'gemini', '--reason', 'обрыв записи',
                    ]),
                    EXIT_OK,
                )
            self.assertIn('## Восстановление', ho_path.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
