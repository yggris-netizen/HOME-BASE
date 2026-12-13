from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
from urllib.parse import parse_qs, urlparse
import zipfile

from store_common import (
    EXIT_ERROR,
    EXIT_OK,
    configure_utf8_stdio,
    is_forbidden_rel_path,
    is_reparse_point,
    scan_secret_lines,
)


def _check_remote_urls(vault: Path) -> list[str]:
    findings: list[str] = []
    try:
        r = subprocess.run(
            ["git", "-C", str(vault), "config", "--get-regexp", r"^remote\..*\.(url|pushurl)$"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:
        return findings
    if r.returncode != 0:
        return findings
    for line in r.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        key, url = parts[0], parts[1].strip()
        remote_name = key.split(".")[1] if len(key.split(".")) >= 2 else key
        if url.startswith("git@") and "://" not in url:
            continue
        parsed = urlparse(url)
        scheme = (parsed.scheme or "").lower()
        if scheme in {"http", "https"}:
            if parsed.username or parsed.password:
                findings.append(remote_name)
                continue
        elif scheme == "ssh":
            if parsed.password or (parsed.username and parsed.username != "git"):
                findings.append(remote_name)
                continue
        q = parse_qs(parsed.query)
        for qk in q:
            if qk.lower() in {"token", "key", "password"}:
                findings.append(remote_name)
                break
    return findings


def _check_history(vault: Path) -> list[str]:
    problems: list[str] = []
    try:
        names_r = subprocess.run(
            ["git", "-C", str(vault), "log", "--all", "--reflog", "--diff-merges=separate", "--name-only", "--format="],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if names_r.returncode == 0:
            for p_line in names_r.stdout.splitlines():
                rp = p_line.strip()
                if rp and is_forbidden_rel_path(rp):
                    problems.append(f"history_path:{rp}")
    except Exception:
        pass

    try:
        patch_r = subprocess.run(
            [
                "git",
                "-C",
                str(vault),
                "log",
                "-p",
                "--all",
                "--reflog",
                "--diff-merges=separate",
                "--",
                ".",
                ":(exclude,glob)**/.env",
                ":(exclude,glob)**/.env.*",
                ":(exclude,glob)**/_private/**",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if patch_r.returncode == 0:
            for lineno, sig in scan_secret_lines(patch_r.stdout):
                problems.append(f"history_secret:{lineno}:{sig}")
    except Exception:
        pass

    try:
        env_ex_r = subprocess.run(
            [
                "git",
                "-C",
                str(vault),
                "log",
                "-p",
                "--all",
                "--reflog",
                "--diff-merges=separate",
                "--",
                ":(glob)**/.env.example",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if env_ex_r.returncode == 0:
            for lineno, sig in scan_secret_lines(env_ex_r.stdout):
                problems.append(f"history_env_example:{lineno}:{sig}")
    except Exception:
        pass

    return problems


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="release.py")
    parser.add_argument("--vault", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    vault = Path(args.vault).resolve() if args.vault else Path(__file__).resolve().parents[2]
    out_path = Path(args.out).resolve()

    # Ensure --out is outside vault
    try:
        out_path.relative_to(vault)
        print("ошибка: --out должен находиться вне хранилища", file=sys.stderr)
        return EXIT_ERROR
    except ValueError:
        pass

    hist_issues = _check_history(vault)
    if hist_issues:
        print("ошибка: найдены проблемы в истории репозитория", file=sys.stderr)
        return EXIT_ERROR

    bad_remotes = _check_remote_urls(vault)
    for rname in bad_remotes:
        print(f"remote: {rname}", file=sys.stderr)
    if bad_remotes:
        return EXIT_ERROR

    # Collect candidate files excluding binary .git objects
    files_to_pack: list[tuple[str, Path]] = []
    for p in sorted(vault.rglob("*")):
        rel = p.relative_to(vault).as_posix()
        if not rel or rel == ".":
            continue
        if rel == ".git" or rel.startswith(".git/"):
            continue
        if "_system/cache" in rel or "__pycache__" in rel or rel.endswith(".lock") or rel == ".lock":
            continue
        if is_forbidden_rel_path(rel):
            continue
        if is_reparse_point(p):
            continue
        if not p.is_file():
            continue
        try:
            content = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            files_to_pack.append((rel, p))
            continue
        if scan_secret_lines(content):
            print(f"ошибка: найдена сигнатура секрета в {rel}", file=sys.stderr)
            return EXIT_ERROR
        files_to_pack.append((rel, p))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel, fp in files_to_pack:
            zf.write(fp, arcname=rel)

    print(f"release: создан архив {out_path} ({len(files_to_pack)} файлов)")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
