from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import parse_qs, urlparse
import zipfile

from store_common import (
    EXIT_ERROR,
    EXIT_OK,
    configure_utf8_stdio,
    is_forbidden_rel_path,
    iter_files,
    scan_secret_lines,
)

COMMIT_MARK = "@@@commit "
LOG = ["-c", "core.quotepath=false", "log", "--all", "--reflog", "--diff-merges=separate"]


class CheckFailed(Exception):
    """Проверку выполнить не удалось: архив не создаётся."""


def _git(vault: Path, args: list[str], ok_codes: tuple[int, ...] = (0,)) -> str:
    try:
        r = subprocess.run(["git", "-C", str(vault), *args], capture_output=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CheckFailed(f"git не запустился или не ответил ({type(exc).__name__})") from exc
    if r.returncode not in ok_codes:
        raise CheckFailed(f"git {args[0] if args[0] != '-c' else 'log'} завершился с кодом {r.returncode}")
    return r.stdout.decode("utf-8", "replace")


def _check_remote_urls(vault: Path) -> list[str]:
    out = _git(vault, ["config", "--get-regexp", r"^remote\..*\.(url|pushurl)$"], ok_codes=(0, 1))
    findings: list[str] = []
    for line in out.splitlines():
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        key, url = parts[0], parts[1].strip()
        name = key[len("remote."):key.rfind(".")]
        if "://" not in url:
            continue  # git@host:path и локальные пути
        parsed = urlparse(url)
        scheme = parsed.scheme.lower()
        bad = False
        if scheme in {"http", "https"}:
            bad = bool(parsed.username or parsed.password)
        elif scheme == "ssh":
            bad = bool(parsed.password or (parsed.username and parsed.username != "git"))
        bad = bad or any(k.lower() in {"token", "key", "password"} for k in parse_qs(parsed.query))
        if bad and name not in findings:
            findings.append(name)
    return findings


def _scan_patch(patch: str) -> list[str]:
    problems: list[str] = []
    commit, path = "?", "?"
    for line in patch.split("\n"):
        if line.startswith(COMMIT_MARK):
            commit = line[len(COMMIT_MARK):][:10]
        elif line.startswith("diff --git "):
            path = line.rsplit(" b/", 1)[-1]
        else:
            for _, rule in scan_secret_lines(line):
                problem = f"history: {commit} {path}: {rule}"
                if problem not in problems:
                    problems.append(problem)
    return problems


def _check_history(vault: Path) -> list[str]:
    names = _git(vault, [*LOG, "--name-only", "--format="])
    problems = [f"history: запрещённый путь {p}" for p in sorted(set(names.splitlines())) if p and is_forbidden_rel_path(p)]
    main_pass = [".", ":(exclude,glob)**/.env", ":(exclude,glob)**/.env.*", ":(exclude,glob)**/_private/**"]
    for spec in (main_pass, [":(glob)**/.env.example"]):
        problems += _scan_patch(_git(vault, [*LOG, "-p", f"--format={COMMIT_MARK}%H%n%B", "--", *spec]))
    return problems


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="release.py")
    parser.add_argument("--vault", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    vault = Path(args.vault).resolve() if args.vault else Path(__file__).resolve().parents[2]
    out_path = Path(args.out).resolve()
    if out_path == vault or vault in out_path.parents:
        print("ошибка: --out должен находиться вне хранилища", file=sys.stderr)
        return EXIT_ERROR

    try:
        findings = _check_history(vault) + [f"remote: {n}" for n in _check_remote_urls(vault)]
    except CheckFailed as exc:
        print(f"ошибка: проверка не выполнена: {exc}; архив не создан", file=sys.stderr)
        return EXIT_ERROR

    files: list[tuple[str, Path]] = []
    for p in iter_files(vault):
        rel = p.relative_to(vault).as_posix()
        parts = rel.split("/")
        if rel.startswith("_system/cache/") or "__pycache__" in parts or parts[-1] == ".lock" or parts[-1].endswith(".pyc"):
            continue
        try:
            text = p.read_bytes().decode("utf-8", "replace")
        except OSError:
            print(f"ошибка: не читается {rel}; архив не создан", file=sys.stderr)
            return EXIT_ERROR
        findings += [f"{rel}:{n}: {rule}" for n, rule in scan_secret_lines(text)]
        files.append((rel, p))

    if findings:
        for finding in findings[:30]:
            print(finding, file=sys.stderr)
        print(f"ошибка: находок {len(findings)}, архив не создан", file=sys.stderr)
        return EXIT_ERROR

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel, fp in files:
            zf.write(fp, arcname=rel)
    print(f"release: создан архив {out_path} ({len(files)} файлов)")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
