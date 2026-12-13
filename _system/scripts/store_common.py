from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import sys
import time
from typing import Iterator

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_LIMIT = 2
EXIT_HASH = 3
EXIT_LOCKED = 4

VALID_STATUS = {"draft", "verified", "stale"}
VALID_AUTHOR = {"human", "ai"}
VALID_TYPES = {
    "note",
    "pattern",
    "tool",
    "concept",
    "decision",
    "source",
    "project",
    "moc",
    "map",
    "journal",
    "charter",
    "card",
    "task",
    "handoff",
    "contract",
    "request",
}
VALID_TASK_STATES = {"open", "claimed", "blocked", "done"}
VALID_HANDOFF_RESULTS = {"in_progress", "done", "partial", "blocked"}
VALID_REQUEST_STATES = {"open", "accepted", "rejected", "done"}

KEY_RE = re.compile(r"^[a-z_]+$")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
TASK_ID_RE = re.compile(r"^T-[0-9]{3,}$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("openai_sk", re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}")),
    ("groq_gsk", re.compile(r"gsk_[A-Za-z0-9]{20,}")),
    ("google_aiza", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    ("github_ghp", re.compile(r"ghp_[A-Za-z0-9]{30,}")),
    ("github_pat", re.compile(r"github_pat_[A-Za-z0-9_]{30,}")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")),
    (
        "secret_assign",
        re.compile(r"(?:API_KEY|TOKEN|SECRET)['\"]?\s*[:=]\s*['\"]?(?=[A-Za-z_-]*[0-9])[A-Za-z0-9_-]{16,}"),
    ),
]


def configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def normalize_text(raw: str) -> str:
    if raw.startswith("\ufeff"):
        raw = raw[1:]
    return raw.replace("\r\n", "\n")


def is_forbidden_rel_path(rel_posix: str) -> bool:
    parts = [p for p in rel_posix.replace("\\", "/").split("/") if p and p != "."]
    if not parts:
        return False
    if "_private" in parts or ".git" in parts:
        return True
    base = parts[-1]
    if base == ".env.example":
        return False
    if base == ".env" or base.startswith(".env."):
        return True
    return False


def is_reparse_point(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if os.name == "nt":
        try:
            st = os.lstat(path)
            attrs = getattr(st, "st_file_attributes", 0)
            file_attribute_reparse_point = 0x0400
            if attrs & file_attribute_reparse_point:
                return True
        except FileNotFoundError:
            return False
        except OSError:
            return True
    return False


def safe_resolve_inside(vault: Path, target_rel: str) -> Path | None:
    if not target_rel or not isinstance(target_rel, str):
        return None
    norm = target_rel.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        return None
    rel_parts = [p for p in norm.split("/") if p and p != "."]
    if not rel_parts or ".." in rel_parts:
        return None
    if is_forbidden_rel_path("/".join(rel_parts)):
        return None
    vault_real = vault.resolve()
    cur = vault_real
    for part in rel_parts[:-1]:
        cur = cur / part
        if cur.exists() and is_reparse_point(cur):
            return None
    candidate = cur / rel_parts[-1]
    if candidate.exists() and is_reparse_point(candidate):
        return None
    resolved = candidate.resolve()
    try:
        resolved.relative_to(vault_real)
    except ValueError:
        return None
    rel_resolved = resolved.relative_to(vault_real).as_posix()
    if is_forbidden_rel_path(rel_resolved):
        return None
    return resolved


def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = content.replace("\r\n", "\n")
    tmp_path = path.parent / f".{path.name}.tmp.{os.getpid()}"
    try:
        with open(tmp_path, "w", encoding=encoding, newline="\n") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _strip_quotes(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and ((s[0] == "\"" and s[-1] == "\"") or (s[0] == "'" and s[-1] == "'")):
        return s[1:-1]
    return s


def parse_frontmatter(raw_text: str) -> tuple[dict[str, object] | None, str, str | None]:
    text = normalize_text(raw_text)
    lines = text.split("\n")
    if not lines or lines[0] != "---":
        return None, text, "E01: отсутствует открывающий ---"
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx] == "---":
            end_idx = idx
            break
    if end_idx is None:
        return None, text, "E01: отсутствует закрывающий ---"

    fm: dict[str, object] = {}
    i = 1
    while i < end_idx:
        line = lines[i]
        if line == "":
            i += 1
            continue
        if ":" not in line:
            return None, text, f"E01: некорректная строка frontmatter: {line}"
        key, rest = line.split(":", 1)
        if not KEY_RE.match(key):
            return None, text, f"E01: недопустимый ключ frontmatter: {key}"
        if key in fm:
            return None, text, f"E01: повтор ключа {key}"
        val_part = rest[1:] if rest.startswith(" ") else rest.lstrip(" ")
        stripped_val = val_part.strip()
        if stripped_val in {"|", ">"} or stripped_val.startswith("{"):
            return None, text, f"E01: неподдерживаемый синтаксис YAML для {key}"
        if val_part == "":
            probe = i + 1
            while probe < end_idx and lines[probe] == "":
                probe += 1
            if probe < end_idx and lines[probe].startswith("  - "):
                items: list[str] = []
                i = probe
                while i < end_idx:
                    item_line = lines[i]
                    if item_line.startswith("  - "):
                        items.append(_strip_quotes(item_line[4:]))
                        i += 1
                    elif item_line == "":
                        i += 1
                    elif not item_line.startswith((" ", "\t")):
                        break
                    else:
                        return None, text, f"E01: неверный элемент списка для {key}"
                fm[key] = items
                continue
            fm[key] = ""
            i = probe
            continue
        if stripped_val.startswith("[") and stripped_val.endswith("]"):
            inner = stripped_val[1:-1].strip()
            if not inner:
                fm[key] = []
            else:
                parts = [_strip_quotes(p) for p in inner.split(",")]
                fm[key] = parts
            i += 1
            continue
        fm[key] = _strip_quotes(val_part)
        i += 1

    body = "\n".join(lines[end_idx + 1 :])
    for req_field in ("type", "description", "status", "author"):
        if req_field not in fm:
            return None, body, f"E02: отсутствует обязательное поле {req_field}"
        val = fm[req_field]
        if not isinstance(val, str) or val.strip() == "":
            return None, body, f"E02: пустое обязательное поле {req_field}"

    f_type = fm["type"]
    f_status = fm["status"]
    f_author = fm["author"]
    if not isinstance(f_type, str) or f_type not in VALID_TYPES:
        return None, body, f"E03: недопустимый type: {f_type}"
    if not isinstance(f_status, str) or f_status not in VALID_STATUS:
        return None, body, f"E03: недопустимый status: {f_status}"
    if not isinstance(f_author, str) or f_author not in VALID_AUTHOR:
        return None, body, f"E03: недопустимый author: {f_author}"

    if "review" in fm and isinstance(fm["review"], str) and fm["review"].strip():
        if not DATE_RE.match(fm["review"].strip()):
            fm.pop("review", None)

    return fm, body, None


def compute_baseline_sha256(project_dir: Path) -> str:
    baseline_dir = project_dir / "baseline"
    h = hashlib.sha256()
    if not baseline_dir.exists() or is_reparse_point(baseline_dir):
        return h.hexdigest()
    md_files = sorted(
        (p for p in baseline_dir.rglob("*.md") if p.is_file() and not is_reparse_point(p)),
        key=lambda p: p.relative_to(baseline_dir).as_posix(),
    )
    for p in md_files:
        rel_posix = p.relative_to(baseline_dir).as_posix()
        content = normalize_text(p.read_text(encoding="utf-8"))
        h.update(rel_posix.encode("utf-8"))
        h.update(b"\x00")
        h.update(content.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def read_text_safe(path: Path) -> str | None:
    """Текст файла в UTF-8 или None, если файл не читается как UTF-8."""
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def iter_files(root: Path, base: Path | None = None) -> Iterator[Path]:
    """Файлы под root в стабильном порядке. Запрещённые пути и ссылки отсекаются по имени."""
    base = base or root
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for name in names:
        path = root / name
        rel = path.relative_to(base).as_posix()
        if is_forbidden_rel_path(rel) or is_reparse_point(path):
            continue
        if path.is_dir():
            yield from iter_files(path, base)
        elif path.is_file():
            yield path


def is_none_line(line: str) -> bool:
    return line.strip().lstrip("-").strip().rstrip(".").lower() in {"нет", "none", "—"}


def parse_sections(body: str) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]] = []
    for line in normalize_text(body).split("\n"):
        if line.startswith("## "):
            sections.append((line.strip(), []))
        elif sections:
            sections[-1][1].append(line)
    return sections


VERDICT_RE = re.compile(r"^-\s+([IN][0-9]+)\s*:\s*(ok|отклонение|нужно решение)\s+[—–-]\s+(\S.*)$")


def parse_verdict(line: str) -> tuple[str, str, str] | None:
    """Строка сверки -> (пункт, вердикт, доказательство)."""
    m = VERDICT_RE.match(line.strip())
    if not m or is_none_line(m.group(3)):
        return None
    return m.group(1), m.group(2), m.group(3).strip()


def charter_items(body: str) -> dict[str, str]:
    """Пункты CHARTER: код -> строка целиком."""
    items: dict[str, str] = {}
    for line in normalize_text(body).split("\n"):
        m = re.match(r"^-\s+([GNIM][0-9]+)\b", line.strip())
        if m:
            items.setdefault(m.group(1), line.strip())
    return items


def _started_key(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def list_handoffs(handoff_dir: Path) -> list[tuple[Path, dict[str, object], str]]:
    """Handoff с корректным frontmatter: по started_at, затем по имени."""
    found: list[tuple[datetime, str, Path, dict[str, object], str]] = []
    if not handoff_dir.is_dir() or is_reparse_point(handoff_dir):
        return []
    for p in handoff_dir.glob("*.md"):
        if not p.is_file() or is_reparse_point(p):
            continue
        raw = read_text_safe(p)
        if raw is None:
            continue
        fm, body, err = parse_frontmatter(raw)
        if err or fm is None:
            continue
        found.append((_started_key(str(fm.get("started_at", ""))), p.stem, p, fm, body))
    found.sort(key=lambda item: (item[0], item[1]))
    return [(p, fm, body) for _, _, p, fm, body in found]


def sha256_text(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def scan_secret_lines(text: str) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    for lineno, line in enumerate(normalize_text(text).split("\n"), 1):
        for sig_name, pat in SECRET_PATTERNS:
            for m in pat.finditer(line):
                matched = m.group(0)
                if "EXAMPLE" in matched or "<" in matched:
                    continue
                hits.append((lineno, sig_name))
    return hits


@contextmanager
def acquire_subproject_lock(sub_dir: Path, attempts: int = 20, delay_sec: float = 0.1) -> Iterator[None]:
    sub_dir.mkdir(parents=True, exist_ok=True)
    lock_path = sub_dir / ".lock"
    if is_reparse_point(lock_path):
        raise RuntimeError(f"E16: .lock является ссылкой/junction: {lock_path}")
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
    locked = False
    try:
        if os.name == "nt":
            import msvcrt

            for _ in range(attempts):
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    locked = True
                    break
                except OSError:
                    time.sleep(delay_sec)
        else:
            import fcntl

            for _ in range(attempts):
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
                    break
                except OSError:
                    time.sleep(delay_sec)
        if not locked:
            raise TimeoutError(f"Блокировка занята: {lock_path}")
        yield
    finally:
        if locked:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        os.close(fd)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
