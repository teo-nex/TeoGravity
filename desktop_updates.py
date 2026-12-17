"""Stage desktop history offline. Activation only changes the fork's launch target."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid

import teogravity as tg

INDEX = "conversation_summaries.db"
HUB = "agyhub_summaries_proto.pb"
FOLDERS = ("conversations", "brain", "annotations", "scratch")
UUID = re.compile(rb"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")


def entries(home):
    # Only history and project definitions. Never follow links to live workspaces.
    base = home / ".gemini"
    root = base / "antigravity"
    if any(p.is_symlink() for p in (home, base, root, base / "config")):
        raise tg.Error("Симлинк в пути истории.")
    if not (root / INDEX).is_file() or not (root / "conversations").is_dir():
        raise tg.Error("Не найдена история desktop или её индекс.")
    paths = [root / name for name in (*FOLDERS, INDEX, HUB)] + [base / "config/projects"]
    if any(p.is_symlink() for p in paths):
        raise tg.Error("Симлинк вместо хранилища истории.")
    for p in [root / INDEX, *(root / "conversations").glob("*.db")]:
        if p.is_symlink() or not p.is_file():
            raise tg.Error("Вместо базы сессии найден симлинк или каталог.")
        for suffix in ("-wal", "-journal"):
            journal = p.with_name(p.name + suffix)
            if journal.is_symlink() or (journal.exists() and journal.stat().st_size):
                raise tg.Error("Незавершённая запись SQLite. Закройте приложение и повторите update.")
    for source in paths:
        if not source.exists():
            continue
        yield source
        if source.is_dir():
            yield from sorted(source.rglob("*"))


def snapshot(home, dest=None):
    """Fingerprint a selected tree, optionally cloning it into a fresh private directory."""
    h = hashlib.sha256()
    for path in entries(home):
        rel = path.relative_to(home)
        target = dest / rel if dest else None
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            link = os.readlink(path)
            if target:
                target.symlink_to(link)
            value = "link:" + link
        elif path.is_dir():
            if target:
                target.mkdir()
            value = "dir"
        elif path.is_file():
            if target:
                shutil.copy2(path, target)
            value = tg.digest(path)
        else:
            raise tg.Error("История содержит специальный файл.")
        h.update(os.fsencode(rel) + b"\0" + os.fsencode(value) + b"\0")
    return h.hexdigest()


def backup(home, dest):
    stamp = snapshot(home, dest)
    if snapshot(dest) != stamp:
        raise tg.Error("Резервная копия отличается от источника.")
    return stamp


def check_db(conn):
    if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise tg.Error("Проверка целостности SQLite не пройдена.")


def hub_ids(blob):
    # Both pinned apps store repeated field 1 entries keyed by a UUID.
    ids = set()
    offset = 0
    while offset < len(blob):
        if blob[offset] != 10:
            raise tg.Error("Неизвестная структура индекса Hub.")
        offset += 1
        size = 0
        for shift in range(0, 35, 7):
            if offset >= len(blob):
                raise tg.Error("Обрыв индекса Hub.")
            byte = blob[offset]
            offset += 1
            size |= (byte & 127) << shift
            if byte < 128:
                break
        end = offset + size
        key = blob[offset+2:offset+38]
        if (byte >= 128 or size < 38 or end > len(blob) or blob[offset:offset+2] != b"\x0a$"
                or not UUID.fullmatch(key) or key in ids):
            raise tg.Error("Некорректная запись Hub.")
        ids.add(key)
        offset = end
    return {key.decode() for key in ids}


def inspect_history(home):
    root = home / ".gemini/antigravity"
    ids = set()
    for db in (root / "conversations").glob("*.db"):
        if db.is_symlink() or not UUID.fullmatch(db.stem.encode()):
            raise tg.Error("Неизвестный формат файла сессии.")
        with contextlib.closing(sqlite3.connect(db.as_uri() + "?immutable=1", uri=True)) as conn:
            check_db(conn)
            conn.execute("SELECT count(*) FROM steps").fetchone()
        ids.add(db.stem)
    with contextlib.closing(sqlite3.connect((root / INDEX).as_uri() + "?immutable=1", uri=True)) as conn:
        check_db(conn)
        indexed = {r[0] for r in conn.execute("SELECT conversation_id FROM conversation_summaries")}
    if not ids or indexed != ids or hub_ids((root / HUB).read_bytes()) != ids:
        raise tg.Error("Список сессий расходится с индексами SQLite или Hub.")
    return ids


def project_links(home):
    base = home / ".gemini"
    index = base / "antigravity" / INDEX
    with contextlib.closing(sqlite3.connect(index.as_uri() + "?immutable=1", uri=True)) as conn:
        rows = conn.execute("SELECT conversation_id, project_id, workspace_uris FROM conversation_summaries")
        links = {session: (project, folders) for session, project, folders in rows}
    for project in {p for p, _ in links.values()} - {"outside-of-project", ""}:
        if not UUID.fullmatch(project.encode()):
            raise tg.Error("Неизвестный идентификатор проекта.")
        path = base / "config/projects" / (project + ".json")
        if path.is_symlink() or not path.is_file() or json.loads(path.read_text()).get("id") != project:
            raise tg.Error("Не найдено описание проекта с нужным идентификатором.")
    return links


def merge_indexes(root, other):
    with contextlib.closing(sqlite3.connect(root / INDEX, uri=True)) as conn:
        conn.execute("ATTACH DATABASE ? AS extra", ((other / INDEX).as_uri() + "?immutable=1",))
        if conn.execute("SELECT version FROM search_schema_version").fetchall() != [(3,)] or \
                conn.execute("SELECT version FROM extra.search_schema_version").fetchall() != [(3,)]:
            raise tg.Error("Неподдерживаемая версия поискового индекса.")
        with conn:
            for table in ("conversation_summaries", "conversation_parents", "conversations_fts"):
                sql = "SELECT sql FROM {}.sqlite_master WHERE type='table' AND name=?"
                schema = [conn.execute(sql.format(db), (table,)).fetchone() for db in ("main", "extra")]
                if not schema[0] or schema[0] != schema[1]:
                    raise tg.Error("Схемы индексов различаются.")
                conn.execute(f"INSERT INTO main.{table} SELECT * FROM extra.{table}")
    with (root / HUB).open("ab") as stream:
        stream.write((other / HUB).read_bytes())


def copy_history(output, *homes):
    links = 0
    for index, home in enumerate(homes):
        for src in entries(home):
            rel = src.relative_to(home)
            if src.is_symlink():
                links += 1
                continue
            if index and rel.parent == Path(".gemini/antigravity") and src.name in (INDEX, HUB):
                continue
            if src.name == ".DS_Store":
                continue
            dest = output / rel
            if src.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            if not dest.exists():
                shutil.copy2(src, dest)
            if not dest.is_file() or tg.digest(dest) != tg.digest(src):
                raise tg.Error("Конфликт файлов проектов или несовпадение контрольных сумм.")
    return links


def migrate(stable, preview, output, already_imported=False):
    a, b = inspect_history(stable), inspect_history(preview)
    if already_imported and not b <= a:
        raise tg.Error("В рабочей истории отсутствуют ранее перенесённые сессии.")
    if not already_imported and a & b:
        raise tg.Error("Совпали идентификаторы разговоров. Автоматическое слияние остановлено.")
    links = copy_history(output, stable) if already_imported else copy_history(output, stable, preview)
    if not already_imported:
        merge_indexes(output / ".gemini/antigravity", preview / ".gemini/antigravity")
    if inspect_history(output) != a | b:
        raise tg.Error("После переноса не совпадает набор сессий.")
    expected = project_links(stable)
    if not already_imported:
        expected.update(project_links(preview))
    if project_links(output) != expected:
        raise tg.Error("После переноса изменились привязки сессий к проектам или папкам.")
    print(f"Stable: {len(a)}, Next: {len(b)}, итог: {len(a | b)}. Ссылок только в бэкапе: {links}.")
    return a | b


def check_reader(cli, home, ids):
    # agy lists only its CLI store. Never point it at either original HOME.
    with tempfile.TemporaryDirectory(dir=home.parent) as tmp:
        root = Path(tmp) / ".gemini/antigravity-cli"
        source = home / ".gemini/antigravity"
        shutil.copytree(source / "conversations", root / "conversations")
        shutil.copy2(source / INDEX, root / INDEX)
        env = dict(HOME=tmp, PATH="/usr/bin:/bin", AGY_CLI_DISABLE_AUTO_UPDATE="true", NO_COLOR="1")
        result = subprocess.run([cli, "conversations", "list", "--limit", "0"], cwd=tmp, env=env,
                                capture_output=True, timeout=90)
        found = {m.decode() for m in UUID.findall(result.stdout)}
        if result.returncode or not ids <= found:
            raise tg.Error("CLI не увидел все сессии на тестовой копии.")
        print(f"agy подтвердил {len(ids)} идентификаторов сессий на копии.")


def verify_next(app, state):
    spec = tg.manifest()
    receipt = tg.verify_desktop(app, state)
    if (receipt["base_version"] != spec["version"]
            or receipt["original_ls_sha256"] != spec["language_server_sha256"]):
        raise tg.Error("Установленная Next не совпадает с закреплённой версией.")
    return receipt


def clone_app(app, state, target):
    target.mkdir(exist_ok=True)
    copy = target / "TeoGravity.app"
    tg.run(["/usr/bin/ditto", app, copy])
    shutil.copy2(state / "installation.json", target / "installation.json")
    tg.verify_desktop(copy, target)


def sources():
    stable_app, state, _, home = tg.desktop_paths(tg.load_config())
    preview, _, preview_app = tg.installation_paths(True)
    return stable_app, state, home or Path.home(), tg.desktop_path({"app": str(preview_app)}), preview


def stage(channels):
    root = tg.updates_root()
    app, state, home, next_app, preview = sources()
    stable = tg.verify_desktop(app, state)
    new = verify_next(next_app, preview)
    cli = tg.verify_cli(preview, tg.builds()["next"]["cli-macos-arm64"])
    if channels["active"] and stable["base_version"] == new["base_version"]:
        raise tg.Error("Эта версия уже активна.")
    key = uuid.uuid4().hex
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        run = Path(tmp) / "release"
        run.mkdir(mode=0o700)
        print("Создаю резервные копии Stable и Next…", flush=True)
        a = backup(home, run / "stable")
        b = backup(preview / "desktop-home", run / "next")
        clone_app(app, state, run / "stable")
        clone_app(next_app, preview, run)
        imported = False
        if channels["active"]:
            previous = json.loads((state / "migration.json").read_text())
            imported = previous.get("next") == b
        merged = run / "desktop-home"
        ids = migrate(run / "stable", run / "next", merged, imported)
        check_reader(cli, merged, ids)
        migration = dict(parent=channels["active"], stable=a, next=b, merged=snapshot(merged),
                         stable_binary=stable["patched_ls_sha256"], next_binary=new["patched_ls_sha256"],
                         count=len(ids))
        if a != snapshot(home) or b != snapshot(preview / "desktop-home"):
            raise tg.Error("За время проверки история изменилась. Повторите update.")
        tg.atomic_json(run / "migration.json", migration)
        run.rename(tg.release_path(key))
    tg.atomic_json(root / "channels.json", dict(channels, pending=key))
    print("Копия проверена. Stable не переключена. Для переключения запустите promote.command.")
    print("Каталог резервных копий:", tg.release_path(key))


def promote(channels):
    if not channels["pending"]:
        raise tg.Error("Нет проверенной копии. Сначала выполните update.")
    run = tg.release_path(channels["pending"])
    info = json.loads((run / "migration.json").read_text())
    app, state, home, next_app, preview = sources()
    if (info["parent"] != channels["active"]
            or tg.verify_desktop(app, state)["patched_ls_sha256"] != info["stable_binary"]
            or tg.verify_desktop(run / "stable/TeoGravity.app", run / "stable")["patched_ls_sha256"] != info["stable_binary"]
            or verify_next(next_app, preview)["patched_ls_sha256"] != info["next_binary"]
            or verify_next(run / "TeoGravity.app", run)["patched_ls_sha256"] != info["next_binary"]):
        raise tg.Error("Установка изменилась после проверки. Повторите update.")
    for source, name in [(run / "stable", "stable"), (run / "next", "next"),
                         (run / "desktop-home", "merged"), (home, "stable"), (preview / "desktop-home", "next")]:
        if snapshot(source) != info[name]:
            raise tg.Error("История или резервная копия изменилась. Повторите update.")
    old = channels.get("previous", []) + [channels["active"]]
    tg.atomic_json(tg.updates_root() / "channels.json", dict(active=channels["pending"], pending=None, previous=old))
    print("Переключено. Запустите start-desktop.command из этого каталога.")
    print("Для группировки по проектам выберите Customize Sidebar → Group By → Project.")


def recover(run, info):
    # Never restore over somebody's newer work. Rebuild a private release instead.
    source = run / "stable"
    if snapshot(source) != info["stable"]:
        raise tg.Error("Повреждён бэкап истории. Откат остановлен.")
    app = source / "TeoGravity.app"
    if tg.verify_desktop(app, source)["patched_ls_sha256"] != info["stable_binary"]:
        raise tg.Error("Повреждён бэкап приложения. Откат остановлен.")
    key = uuid.uuid4().hex
    with tempfile.TemporaryDirectory(dir=tg.updates_root()) as tmp:
        restored = Path(tmp) / "restored"
        clone_app(app, source, restored)
        copy_history(restored / "desktop-home", source)
        if inspect_history(restored / "desktop-home") != inspect_history(source):
            raise tg.Error("Не удалось восстановить историю.")
        if info["parent"]:
            previous = tg.release_path(info["parent"]) / "migration.json"
            shutil.copy2(previous, restored / "migration.json")
        else:
            tg.atomic_json(restored / "migration.json", {})
        restored.rename(tg.release_path(key))
    return key


def rollback(channels):
    if not channels["active"] or not channels.get("previous"):
        raise tg.Error("Нет активированного обновления для отката.")
    previous = channels["previous"][-1]
    current = tg.release_path(channels["active"])
    info = json.loads((current / "migration.json").read_text())
    if previous != info["parent"]:
        raise tg.Error("Цепочка версий повреждена.")
    try:
        if previous is None:
            app, state, home = tg.installed_desktop(tg.load_config()), tg.STATE, Path.home()
        else:
            state = tg.release_path(previous)
            app, home = state / "TeoGravity.app", state / "desktop-home"
        intact = (tg.verify_desktop(app, state)["patched_ls_sha256"] == info["stable_binary"]
                  and snapshot(home) == info["stable"])
    except (OSError, tg.Error, ValueError, KeyError):
        intact = False
    if not intact:
        print("Прежняя установка изменилась. Восстанавливаю бэкап в отдельную папку.")
        previous = recover(current, info)
    tg.atomic_json(tg.updates_root() / "channels.json",
                   dict(active=previous, pending=None, previous=channels["previous"][:-1]))
    print("Возвращена предыдущая версия. Новые чаты сохранены в", tg.release_path(channels["active"]))


@contextlib.contextmanager
def locked(path):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise tg.Error("Закройте Stable и Next или дождитесь окончания обновления.") from exc
        yield


def main():
    parser = argparse.ArgumentParser(description="TeoGravity desktop: проверка обновления и откат")
    actions = {"update": stage, "promote": promote, "rollback": rollback}
    parser.add_argument("action", choices=actions)
    args = parser.parse_args()
    tg.mac_only()
    os.umask(0o077)
    root = tg.updates_root()
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        raise tg.Error("Каталог обновлений должен быть личным с правами 0700.")
    with locked(root / "update.lock"), contextlib.ExitStack() as locks:
        locks.enter_context(locked(tg.STATE / "launcher.lock"))
        if args.action != "rollback":
            locks.enter_context(locked(tg.installation_paths(True)[0] / "launcher.lock"))
        actions[args.action](tg.activation())


if __name__ == "__main__":
    try:
        main()
    except (tg.Error, OSError, ValueError, KeyError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        sys.exit(f"TeoGravity: {exc}")
