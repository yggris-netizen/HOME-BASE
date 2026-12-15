"""Мастерская: локальная страница управления проектами. Только 127.0.0.1, стандартная библиотека."""
import datetime
import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STUDIO = pathlib.Path(__file__).resolve().parent
TOOLS = STUDIO / "tools"
REGISTRY = STUDIO / "projects.json"
GROUPS = STUDIO / "groups.json"
STATE = STUDIO / "state.json"
MODELS = STUDIO / "models.json"
HOME_FOR_NEW = STUDIO.parent
TOKEN = secrets.token_urlsafe(24)
PORT = int(os.environ.get("STUDIO_PORT", "8765"))
NAME = re.compile(r"[\w][\w\- ]{0,39}")
COMMON = "_common"

AGENTS = """# Правила проекта {name}

## Начало и конец работы
- Перед задачей прочитай STATUS.md и HANDOFF.md.
- Незаконченную задачу продолжай с записанного места.
- После каждого шага дописывай в HANDOFF.md: что сделано и что дальше.
- Задача не закончена, пока проверка не выдаёт CHECK OK:
  pwsh -NoProfile -File "{check}" -ProjectRoot .

## Защита
- Секреты (.env, ключи, токены) не записывать в файлы проекта и чаты.
- Безвозвратно ничего не удалять: устаревшее переносить в _archive/.
- contracts/ менять только по согласию владельца.
"""

AGENTS_GROUP = """
## Большой проект
- Этот проект входит в большой. Файлы в пакете с префиксом @ (@common/..., @имя/...) только для чтения,
  в ответ их не включать.
- Работай только в своей папке. Интерфейс с соседями только через их contracts/.
- Нужно изменение у соседа или в общих контрактах: не делай его сам, опиши словами, что нужно.
  Владелец отправит запрос соседу.
"""


class Refusal(Exception):
    pass


def run(args, cwd=None):
    env = dict(os.environ, NO_COLOR="1", PYTHONUTF8="1")
    done = subprocess.run(args, cwd=cwd, env=env, capture_output=True, stdin=subprocess.DEVNULL,
                          encoding="utf-8", errors="replace", timeout=600)
    return done.returncode, re.sub(r"\x1b\[[0-9;]*m", "", done.stdout + done.stderr).strip()


def tool(name, root, *extra):
    return run(["pwsh", "-NoProfile", "-File", str(TOOLS / name), "-ProjectRoot", str(root), *extra])


def load(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def store(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def projects():
    return load(REGISTRY, {})


def groups():
    return load(GROUPS, {})


def models():
    return json.loads(MODELS.read_text(encoding="utf-8"))


def model_limit(name):
    return next((m["max_bytes"] for m in models() if m["name"] == name), 100000)


def last_model(project, set_to=None):
    """Последняя модель, работавшая над проектом (у каждого проекта своя)."""
    state = load(STATE, {})
    if set_to:
        state[project] = set_to
        store(STATE, state)
    return state.get(project, "")


def remember(key, path):
    data = projects()
    data[key] = str(path)
    store(REGISTRY, data)


def root_of(key):
    path = projects().get(key or "")
    if not path or not pathlib.Path(path).is_dir():
        raise Refusal("Выберите проект.")
    return pathlib.Path(path)


def group_of(key):
    for name, g in groups().items():
        if key == g["common"] or key in g["members"]:
            return name, g
    return None, None


def neighbours(key):
    _, g = group_of(key)
    return [k for k in ([g["common"]] + g["members"]) if k != key] if g else []


def catalog():
    member_of = {}
    for name, g in groups().items():
        for k in [g["common"]] + g["members"]:
            member_of[k] = name
    return {"projects": [{"key": k, "group": member_of.get(k, "")} for k in sorted(projects())],
            "groups": sorted(groups())}


def add_missing(root, name, in_group=False):
    """Дописывает только отсутствующие файлы памяти. Существующие не трогает."""
    today = datetime.date.today().isoformat()
    agents = AGENTS.format(name=name, check=TOOLS / "check.ps1") + (AGENTS_GROUP if in_group else "")
    files = {
        "AGENTS.md": agents,
        "STATUS.md": f"# STATUS - {name}\n\n- Дата: {today}\n- Этап: начало\n",
        "HANDOFF.md": f"# HANDOFF - {name}\n\n- {today}: проект подключён к мастерской. Дальше: описать цель в STATUS.md.\n",
        ".gitignore": ".env\n.env.*\n__pycache__/\nnode_modules/\n_archive/apply-backup-*/\n",
    }
    created = []
    for rel, text in files.items():
        if not (root / rel).exists():
            (root / rel).write_text(text, encoding="utf-8")
            created.append(rel)
    return created


def append_line(root, text):
    handoff = root / "HANDOFF.md"
    old = handoff.read_text(encoding="utf-8-sig") if handoff.exists() else ""
    gap = "" if not old or old.endswith("\n") else "\n"
    with handoff.open("a", encoding="utf-8") as f:
        f.write(f"{gap}- {datetime.date.today().isoformat()}: {text}\n")


def in_git(root):
    return run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"])[0] == 0


def valid_name(name):
    if not NAME.fullmatch(name or ""):
        raise Refusal("Название: буквы, цифры, пробел, дефис (до 40 знаков).")
    return name


def new_project(data):
    name = valid_name((data.get("name") or "").strip())
    root = HOME_FOR_NEW / name
    if root.exists() or name in projects() or name in groups():
        raise Refusal("Такая папка или проект уже есть.")
    root.mkdir()
    add_missing(root, name)
    for folder in ("contracts", "decisions", "_archive"):
        (root / folder).mkdir()
    if not in_git(root):
        run(["git", "init", "-q"], cwd=root)
    tool("check.ps1", root, "-UpdateContracts")
    remember(name, root)
    return {"text": f"Создан проект: {root}", "name": name}


def attach(raw, key_for):
    raw = (raw or "").strip().strip('"')
    root = pathlib.Path(raw)
    if not raw or not root.is_absolute() or not root.is_dir():
        raise Refusal("Нет такой папки. Укажите полный путь, например E:\\Projects\\shop.")
    root = root.resolve()
    if root == pathlib.Path(root.anchor) or root == pathlib.Path.home() or STUDIO.is_relative_to(root) \
            or any(ch in str(root) for ch in '&|<>^%"'):
        raise Refusal("Эту папку подключать нельзя: выберите папку конкретного проекта.")
    key = key_for(root)
    for other, path in projects().items():
        if pathlib.Path(path) == root:
            raise Refusal(f"Эта папка уже подключена как «{other}».")
    if key in projects():
        raise Refusal("Проект с таким названием уже подключён.")
    return root, key


def connect(data):
    root, key = attach(data.get("path"), lambda r: r.name)
    created = add_missing(root, key)
    remember(key, root)
    return {"text": f"Подключён: {root}\nДобавлено: {', '.join(created) or 'ничего (всё уже было)'}", "name": key}


def new_group(data):
    name = valid_name((data.get("name") or "").strip())
    root = HOME_FOR_NEW / name
    if root.exists() or name in groups() or name in projects():
        raise Refusal("Такая папка, группа или проект уже есть.")
    common = root / COMMON
    common.mkdir(parents=True)
    if not in_git(root):
        run(["git", "init", "-q"], cwd=root)
    (root / ".gitignore").write_text(".env\n.env.*\n__pycache__/\nnode_modules/\n_archive/apply-backup-*/\n", encoding="utf-8")
    key = f"{name}/общее"
    add_missing(common, f"{name}: общее", True)
    for folder in ("contracts", "decisions", "requests"):
        (common / folder).mkdir()
    (common / "GOAL.md").write_text(f"# Цель большого проекта {name}\n\n- Что строим:\n- Чего не делаем:\n- Что нельзя нарушать:\n", encoding="utf-8")
    (common / "ARCHITECTURE.md").write_text(f"# Архитектура {name}\n\n- Подпроекты и их границы:\n- Как они взаимодействуют (контракты):\n", encoding="utf-8")
    tool("check.ps1", common, "-UpdateContracts")
    remember(key, common)
    all_groups = groups()
    all_groups[name] = {"path": str(root), "common": key, "members": []}
    store(GROUPS, all_groups)
    return {"text": f"Создан большой проект: {root}\nОбщие файлы: {common}\nДобавьте подпроекты.", "name": key}


def pick_group(name):
    g = groups().get(name or "")
    if not g:
        raise Refusal("Выберите большой проект.")
    return name, g


def join_group(group, key, root):
    all_groups = groups()
    all_groups[group]["members"].append(key)
    store(GROUPS, all_groups)
    append_line(pathlib.Path(projects()[all_groups[group]["common"]]), f"в большой проект добавлен подпроект «{key.split('/', 1)[1]}».")


def new_sub(data):
    group, g = pick_group(data.get("group"))
    sub = valid_name((data.get("name") or "").strip())
    key = f"{group}/{sub}"
    root = pathlib.Path(g["path"]) / sub
    if root.exists() or key in projects():
        raise Refusal("Такой подпроект или папка уже есть.")
    root.mkdir()
    add_missing(root, key, True)
    for folder in ("contracts", "decisions"):
        (root / folder).mkdir()
    tool("check.ps1", root, "-UpdateContracts")
    remember(key, root)
    join_group(group, key, root)
    return {"text": f"Создан подпроект: {root}", "name": key}


def join_existing(data):
    group, g = pick_group(data.get("group"))
    root, key = attach(data.get("path"), lambda r: f"{group}/{r.name}")
    created = add_missing(root, key, True)
    agents = root / "AGENTS.md"
    if "## Большой проект" not in agents.read_text(encoding="utf-8-sig"):
        with agents.open("a", encoding="utf-8") as f:
            f.write(AGENTS_GROUP)
    remember(key, root)
    join_group(group, key, root)
    return {"text": f"Включён в «{group}»: {root}\nДобавлено: {', '.join(created) or 'ничего'}; правила большого проекта дописаны в AGENTS.md", "name": key}


def rename_key(old, new):
    data = projects()
    data[new] = data.pop(old)
    store(REGISTRY, data)
    state = load(STATE, {})
    if old in state:
        state[new] = state.pop(old)
        store(STATE, state)


def include_project(data):
    """Отдельный проект становится подпроектом большого. Папка остаётся на месте."""
    key = data.get("name")
    group, g = pick_group(data.get("group"))
    if key not in projects() or group_of(key)[0]:
        raise Refusal("Выберите отдельный проект (не входящий в большой).")
    new_key = f"{group}/{key}"
    if new_key in projects():
        raise Refusal("В большом проекте уже есть подпроект с таким названием.")
    root = root_of(key)
    agents = root / "AGENTS.md"
    old = agents.read_text(encoding="utf-8-sig") if agents.exists() else ""
    if "## Большой проект" not in old:
        with agents.open("a", encoding="utf-8") as f:
            f.write(AGENTS_GROUP)
    rename_key(key, new_key)
    join_group(group, new_key, root)
    append_line(root, f"включён в большой проект «{group}».")
    return {"text": f"«{key}» теперь подпроект большого проекта «{group}».\nПапка осталась на месте: {root}", "name": new_key}


def detach_project(data):
    """Подпроект становится отдельным проектом. Файлы и история сохраняются."""
    key = data.get("name")
    group, g = group_of(key)
    if not g or key == g["common"]:
        raise Refusal("Выберите подпроект (не «общее»).")
    if requests_for(key):
        raise Refusal("К этому подпроекту есть открытые запросы. Сначала нажмите «Закрыть запросы».")
    sub = key.split("/", 1)[1]
    if sub in projects() or sub in groups():
        raise Refusal(f"Уже есть проект с названием «{sub}». Переименуйте папку подпроекта и повторите.")
    root = root_of(key)
    group_root = pathlib.Path(g["path"])
    note = ""
    if root.is_relative_to(group_root):
        dest = HOME_FOR_NEW / sub
        if dest.exists():
            raise Refusal(f"Папка {dest} уже существует.")
        shutil.move(str(root), str(dest))
        run(["git", "-C", str(group_root), "add", "-A", "--", sub])
        if run(["git", "-C", str(group_root), "status", "--porcelain", "--", sub])[1]:
            run(["git", "-C", str(group_root), "commit", "-m", f"chore: подпроект {sub} вынесен из большого проекта", "--", sub])
        if not in_git(dest):
            run(["git", "init", "-q"], cwd=dest)
        root = dest
        note = f"Папка перенесена: {dest}\nИстория до переноса осталась в репозитории большого проекта."
    else:
        note = f"Папка осталась на месте: {root}"
    agents = root / "AGENTS.md"
    if agents.exists():
        text = agents.read_text(encoding="utf-8-sig")
        if AGENTS_GROUP in text:
            agents.write_text(text.replace(AGENTS_GROUP, ""), encoding="utf-8")
    data_g = groups()
    data_g[group]["members"].remove(key)
    store(GROUPS, data_g)
    registry = projects()
    registry[key] = str(root)
    store(REGISTRY, registry)
    rename_key(key, sub)
    append_line(pathlib.Path(projects()[g["common"]]), f"подпроект «{sub}» выделен в отдельный проект.")
    append_line(root, f"выделен из большого проекта «{group}» в отдельный проект.")
    return {"text": f"«{sub}» теперь отдельный проект.\n{note}", "name": sub}


def requests_for(key):
    _, g = group_of(key)
    if not g:
        return []
    folder = pathlib.Path(projects()[g["common"]]) / "requests"
    found = []
    if folder.is_dir():
        for f in sorted(folder.glob("*.md")):
            head = f.read_text(encoding="utf-8-sig", errors="replace").splitlines()[:2]
            if f"to: {key}" in head:
                found.append(f)
    return found


def send_request(data):
    frm, to = data.get("name"), data.get("to")
    text = (data.get("text") or "").strip()
    group, g = group_of(frm)
    if not g or to not in neighbours(frm):
        raise Refusal("Запрос можно отправить только соседу по большому проекту.")
    if not text:
        raise Refusal("Напишите, что нужно от соседа.")
    folder = pathlib.Path(projects()[g["common"]]) / "requests"
    folder.mkdir(exist_ok=True)
    slug = lambda k: re.sub(r"[^\w\-]+", "_", k.split("/", 1)[1])
    path = folder / f"{datetime.date.today().isoformat()}-{slug(frm)}-to-{slug(to)}-{secrets.token_hex(2)}.md"
    path.write_text(f"to: {to}\nfrom: {frm}\n\n{text}\n", encoding="utf-8")
    append_line(pathlib.Path(projects()[g["common"]]), f"запрос {frm} -> {to}.")
    return {"text": f"Запрос отправлен. Он попадёт в пакет проекта «{to}» (только для чтения).\n{path.name}"}


def close_requests(data):
    key = data.get("name")
    mine = requests_for(key)
    if not mine:
        raise Refusal("Открытых запросов к этому проекту нет.")
    archive = mine[0].parent / "_archive"
    archive.mkdir(exist_ok=True)
    for f in mine:
        shutil.move(str(f), str(archive / f.name))
    return {"text": f"Запросов закрыто: {len(mine)} (перенесены в requests\\_archive)."}


def info(data):
    key = data.get("name")
    root = root_of(key)
    base = root / "modules" if (root / "modules").is_dir() else root
    folders = sorted(p.name for p in base.iterdir()
                     if p.is_dir() and not p.name.startswith((".", "_")) and p.name not in ("node_modules", "venv"))
    group, _ = group_of(key)
    parts = [f"Папка: {root}"]
    if group:
        parts.append(f"Большой проект: {group}. Открытых запросов к этому проекту: {len(requests_for(key))}")
    for rel in ("STATUS.md", "HANDOFF.md"):
        if (root / rel).exists():
            lines = (root / rel).read_text(encoding="utf-8-sig", errors="replace").splitlines()
            parts.append("\n".join(lines if rel == "STATUS.md" else lines[-3:]))
    tail = lambda rel, n: "\n".join((root / rel).read_text(encoding="utf-8-sig", errors="replace").splitlines()[-n:]) \
        if (root / rel).exists() else ""
    return {"text": "\n\n".join(parts), "folders": folders, "model": last_model(key),
            "group": group or "", "neighbours": neighbours(key), "path": str(root),
            "requests": len(requests_for(key)), "status": tail("STATUS.md", 12), "handoff": tail("HANDOFF.md", 4)}


def read_block(label, path):
    text = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r", "").rstrip("\n")
    return f"--- FILE: {label} ---\n{text}\n--- END FILE: {label} ---\n\n"


def group_context(key):
    """Файлы только для чтения: общее, контракты соседей и запросы к этому проекту."""
    group, g = group_of(key)
    if not g:
        return []
    blocks = []
    common = pathlib.Path(projects()[g["common"]])
    if key != g["common"]:
        for rel in ("GOAL.md", "ARCHITECTURE.md"):
            if (common / rel).exists():
                blocks.append(read_block(f"@common/{rel}", common / rel))
        for f in sorted((common / "contracts").glob("*.md")):
            blocks.append(read_block(f"@common/contracts/{f.name}", f))
    for other in neighbours(key):
        if other == g["common"]:
            continue
        root = pathlib.Path(projects()[other])
        short = other.split("/", 1)[1]
        if (root / "STATUS.md").exists():
            blocks.append(read_block(f"@{short}/STATUS.md", root / "STATUS.md"))
        for f in sorted((root / "contracts").glob("*.md")) if (root / "contracts").is_dir() else []:
            blocks.append(read_block(f"@{short}/contracts/{f.name}", f))
    for f in requests_for(key):
        blocks.append(read_block(f"@common/requests/{f.name}", f))
    return blocks


def pack(data):
    key = data.get("name")
    root = root_of(key)
    model = data.get("model") or ""
    last_model(key, model)
    limit = model_limit(model)
    extra_blocks = group_context(key)
    extra_size = sum(len(b.encode("utf-8")) for b in extra_blocks) + 400
    out = pathlib.Path(tempfile.mkdtemp()) / "pack.txt"
    extra = ["-NoClipboard", "-OutFile", str(out), "-MaxBytes", str(max(limit - extra_size, 20000)),
             "-Task", (data.get("task") or "").strip() or "Продолжи работу."]
    if data.get("folder"):
        extra += ["-Module", data["folder"]]
    code, text = tool("pack.ps1", root, *extra)
    if code or not out.exists():
        raise Refusal(text)
    pack_text = out.read_text(encoding="utf-8")
    if extra_blocks:
        marker = re.search(r"=== ФАЙЛЫ ЗАКОНЧИЛИСЬ: (\d+) ===", pack_text)
        total = int(marker[1]) + len(extra_blocks)
        note = "Файлы ниже с префиксом @ только для чтения (общее и соседи). Не включай их в ответ.\n\n"
        pack_text = pack_text[:marker.start()] + note + "".join(extra_blocks) + \
            f"=== ФАЙЛЫ ЗАКОНЧИЛИСЬ: {total} ===" + pack_text[marker.end():]
        text += f"\nИз большого проекта добавлено файлов: {len(extra_blocks)}"
    size = len(pack_text.encode("utf-8"))
    if size > limit:
        raise Refusal(f"Пакет {size} байт, а модели «{model}» отведено {limit}. Выберите папку внутри проекта.")
    return {"text": text, "pack": pack_text}


def apply(data):
    root = root_of(data.get("name"))
    answer = data.get("answer") or ""
    if not answer.strip():
        raise Refusal("Вставьте ответ чата в поле.")
    source = pathlib.Path(tempfile.mkdtemp()) / "answer.txt"
    source.write_text(answer, encoding="utf-8")
    extra = ["-InputFile", str(source)] + (["-Apply"] if data.get("write") else [])
    code, text = tool("apply.ps1", root, *extra)
    return {"text": text, "ok": code == 0}


def check(data):
    code, text = tool("check.ps1", root_of(data.get("name")))
    return {"text": text, "ok": code == 0}


def accept_contracts(data):
    code, text = tool("check.ps1", root_of(data.get("name")), "-UpdateContracts")
    return {"text": "Изменения контрактов приняты.\n" + text if not code else text, "ok": code == 0}


def check_group(data):
    group, g = group_of(data.get("name"))
    if not g:
        raise Refusal("Этот проект не входит в большой.")
    lines, ok = [], True
    for key in [g["common"]] + g["members"]:
        code, text = tool("check.ps1", root_of(key))
        ok &= code == 0
        lines.append(f"{key}: {'OK' if code == 0 else 'НЕ ПРОЙДЕНА'}")
        if code:
            lines += ["    " + ln for ln in text.splitlines()[-6:]]
    return {"text": "\n".join(lines), "ok": bool(ok)}


def save(data):
    key = data.get("name")
    root = root_of(key)
    note = " ".join((data.get("note") or "").split())
    model = data.get("model") or ""
    if model:
        last_model(key, model)
        note = f"[{model}] {note}" if note else ""
    if not in_git(root):
        run(["git", "init", "-q"], cwd=root)
    changed = run(["git", "status", "--porcelain", "--", "."], cwd=root)[1]
    if changed and note:
        append_line(root, note)
    code, text = tool("check.ps1", root)
    log = [text]
    if code:
        log.append("Не сохранено: проверка не пройдена. Если забыта запись передачи, заполните «Что сделано».")
        return {"text": "\n".join(log), "ok": False}
    if changed:
        run(["git", "add", "."], cwd=root)
        message = ["-m", "chore: save progress"] + (["-m", note] if note else [])
        code, text = run(["git", "commit", *message, "--", "."], cwd=root)
        log.append(text)
        if code:
            return {"text": "\n".join(log), "ok": False}
    else:
        log.append("Новых изменений нет.")
    if run(["git", "-C", str(root), "remote"])[1]:
        code, text = run(["git", "push", "origin", "HEAD"], cwd=root)
        log.append(text)
    else:
        code = 0
        log.append("Сохранено на этом компьютере (удалённый репозиторий не настроен).")
    return {"text": "\n".join(log), "ok": code == 0}


def open_code(data):
    root = root_of(data.get("name"))
    code = shutil.which("code")
    if not code:
        raise Refusal(f"VS Code не найден. Откройте папку вручную: {root}")
    subprocess.Popen([code, str(root)])
    return {"text": f"VS Code открывает: {root}"}


ACTIONS = {"new": new_project, "connect": connect, "newgroup": new_group, "newsub": new_sub,
           "join": join_existing, "include": include_project, "detach": detach_project, "request": send_request, "closerequests": close_requests,
           "info": info, "pack": pack, "apply": apply, "check": check, "accept": accept_contracts,
           "checkgroup": check_group, "save": save, "code": open_code}
CHANGES_LIST = {"new", "connect", "newgroup", "newsub", "join", "include", "detach"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body, kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        # protects against DNS rebinding
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_GET(self):
        if not self.local() or self.path != "/":
            return self.send(404, b"not found", "text/plain")
        page = (STUDIO / "page.html").read_text(encoding="utf-8")
        page = page.replace("__TOKEN__", TOKEN).replace("__CATALOG__", json.dumps(catalog())) \
            .replace("__MODELS__", json.dumps([{"name": m["name"], "url": m["url"]} for m in models()]))
        self.send(200, page.encode(), "text/html")

    def do_POST(self):
        # the token is known only to our own page: other sites cannot call actions
        if not self.local() or self.headers.get("X-Token") != TOKEN:
            return self.send(403, json.dumps({"text": "Обновите страницу (F5)."}).encode())
        name = self.path.lstrip("/")
        action = ACTIONS.get(name)
        if not action:
            return self.send(404, b"{}")
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            result = dict({"ok": True}, **action(data))
            if name in CHANGES_LIST:
                result["catalog"] = catalog()
        except Refusal as e:
            result = {"ok": False, "text": str(e)}
        except Exception as e:
            result = {"ok": False, "text": f"Ошибка: {type(e).__name__}: {e}"}
        self.send(200, json.dumps(result, ensure_ascii=False).encode())


def main():
    url = f"http://127.0.0.1:{PORT}/"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        print("Мастерская уже запущена:", url)
        webbrowser.open(url)
        return
    print(f"Мастерская: {url}\nПока вы работаете, это окно не закрывайте (можно свернуть).")
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    server.serve_forever()


if __name__ == "__main__":
    main()
