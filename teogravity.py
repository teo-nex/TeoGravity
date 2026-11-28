#!/usr/bin/env python3
"""TeoGravity: reproducible local Antigravity copy and a user-owned SSH tunnel."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.parse

VERSION = "0.1.0"
ROOT = Path(__file__).resolve().parent
STATE = Path.home() / "Library/Application Support/TeoGravity"
CONFIG = STATE / "config.json"
DEFAULT_APP = Path.home() / "Applications/TeoGravity.app"
LS_REL = Path("Contents/Resources/bin/language_server")
PATCHES = ((b"ineligible", b"inexigible", 13), (b"https_proxy", b"AG_LS_PROXY", 1))


class Error(Exception):
    pass


def run(args, **kwargs):
    result = subprocess.run([str(x) for x in args], capture_output=True, **kwargs)
    if result.returncode:
        detail = result.stderr.decode(errors="replace")[-2000:]
        raise Error(f"{Path(str(args[0])).name}: {detail.strip()}")
    return result


def mac_only():
    if sys.platform != "darwin":
        raise Error("Эта версия поддерживает только macOS Apple Silicon.")


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else _digest(stream)


def _digest(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(block)
    return h.hexdigest()


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise Error("Отказ: файл состояния является симлинком.")
    fd, name = tempfile.mkstemp(prefix=".teogravity-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def manifest():
    return json.loads((ROOT / "supported-builds.json").read_text())["macos-arm64"]


def validate_alias(alias):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", alias):
        raise Error("Нужен простой SSH alias из ~/.ssh/config, без @, пробелов и флагов.")
    return alias


def validate_port(port):
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        raise Error("Локальный порт должен быть от 1024 до 65535.")
    return port


def ssh_base(alias):
    return ["/usr/bin/ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=10", "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3"]


def configure(args):
    mac_only()
    alias = validate_alias(args.ssh_alias)
    config = {"ssh_alias": alias, "socks_port": validate_port(args.port),
              "app": str(DEFAULT_APP), "profile": str(STATE / "profile")}
    if CONFIG.exists() and not args.replace:
        raise Error("Конфигурация уже есть; для изменений используйте configure --replace.")
    atomic_json(CONFIG, config)
    print(f"Настройка сохранена локально: {CONFIG}")


def load_config(path=CONFIG):
    path = Path(path)
    if path.is_symlink() or path.stat().st_mode & 0o077 or path.stat().st_uid != os.getuid():
        raise Error("Конфигурация должна быть обычным файлом с правами 0600.")
    c = json.loads(path.read_text())
    validate_alias(c["ssh_alias"])
    validate_port(c["socks_port"])
    if not Path(c["app"]).is_absolute() or not Path(c["profile"]).is_absolute():
        raise Error("Пути приложения и профиля должны быть абсолютными.")
    return c


def patch_bytes(data):
    for old, new, expected in PATCHES:
        if len(old) != len(new) or data.count(old) != expected or data.count(new):
            raise Error("Сигнатуры не совпали с проверенной сборкой. Патч остановлен.")
    for old, new, _ in PATCHES:
        data = data.replace(old, new)
    return data


def verify_original(source, spec):
    if source.is_symlink() or not source.is_dir():
        raise Error("Источник должен быть существующим .app, не симлинком.")
    info = plistlib.loads((source / "Contents/Info.plist").read_bytes())
    if info.get("CFBundleShortVersionString") != spec["version"] or info.get("CFBundleIdentifier") != "com.google.antigravity":
        raise Error("Версия/идентификатор не совпали с поддерживаемой сборкой.")
    run(["/usr/bin/codesign", "--verify", "--deep", "--strict", source])
    run(["/usr/bin/codesign", "--verify", '-R=anchor apple generic and certificate leaf[subject.OU] = "EQHXZ8M8AV"', source])
    if digest(source / LS_REL) != spec["language_server_sha256"]:
        raise Error("SHA-256 language_server не совпал. Неизвестная или изменённая сборка.")
    return info


def prepare(args):
    mac_only()
    source = Path(args.source).expanduser().absolute()
    destination = DEFAULT_APP
    spec = manifest()
    verify_original(source, spec)
    if destination.exists() or destination.is_symlink():
        raise Error(f"{destination} уже существует. Сохраните/переименуйте её перед переустановкой.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Stage in the destination's filesystem; publish only after signature verification.
    with tempfile.TemporaryDirectory(prefix=".teogravity-", dir=destination.parent) as tmp:
        copy = Path(tmp) / "TeoGravity.app"
        run(["/usr/bin/ditto", source, copy])
        server = copy / LS_REL
        data = patch_bytes(server.read_bytes())
        server.write_bytes(data)
        run(["/usr/bin/codesign", "--force", "--sign", "-", server])
        entitlements = plistlib.loads(run(["/usr/bin/codesign", "-d", "--entitlements", ":-", source]).stdout)
        entitlements["com.apple.security.cs.disable-library-validation"] = True
        ent = Path(tmp) / "entitlements.plist"
        ent.write_bytes(plistlib.dumps(entitlements))
        # Keep Google identifiers/frameworks; re-seal the changed outer bundle only.
        run(["/usr/bin/codesign", "--force", "--sign", "-", "--preserve-metadata=identifier,flags,runtime",
             "--entitlements", ent, copy])
        run(["/usr/bin/codesign", "--verify", "--deep", "--strict", copy])
        # A verified, locally modified copy is not a notarized Google release.
        # Remove quarantine only from this new copy, never from /Applications or the OS.
        run(["/usr/bin/xattr", "-dr", "com.apple.quarantine", copy])
        receipt = {"tool_version": VERSION, "base_version": spec["version"],
                   "original_ls_sha256": spec["language_server_sha256"],
                   "patched_ls_sha256": digest(server), "ad_hoc_signed": True,
                   "disable_library_validation": True}
        os.rename(copy, destination)
    atomic_json(STATE / "installation.json", receipt)
    print(f"Локальная копия подготовлена: {destination}")
    print("Запуск: ./start.command. Войдите своим Google-аккаунтом в отдельном профиле.")


def fetch(args):
    mac_only()
    spec = manifest()
    cache = STATE / "downloads"
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    archive = cache / f"Antigravity-{spec['version']}-arm64.dmg"
    if archive.exists() or archive.is_symlink():
        raise Error(f"Архив уже существует: {archive}. Для установки используйте prepare с .app из DMG.")
    # Download to a fresh private file; TLS is verified; no third-party mirrors.
    fd, temp = tempfile.mkstemp(prefix="download-", suffix=".dmg", dir=cache)
    try:
        with os.fdopen(fd, "wb") as output, urllib.request.urlopen(spec["official_dmg_url"], timeout=60) as response:
            final = urllib.parse.urlsplit(response.url)
            if final.scheme != "https" or final.hostname != "storage.googleapis.com":
                raise Error("Неожиданный адрес скачивания.")
            shutil.copyfileobj(response, output)
        if Path(temp).stat().st_size != spec["dmg_size"]:
            raise Error("Размер официального DMG не совпал.")
        run(["/usr/bin/hdiutil", "verify", temp])
        os.rename(temp, archive)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    # Attach read-only; prepare checks Google's code signature and the pinned LS hash.
    mounted = plistlib.loads(run(["/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-plist", archive]).stdout)
    mounts = [Path(x["mount-point"]) for x in mounted["system-entities"] if "mount-point" in x]
    try:
        sources = [app for mount in mounts for app in mount.glob("*.app") if app.name == "Antigravity.app"]
        if len(sources) != 1:
            raise Error("В DMG не найдено единственное Antigravity.app.")
        prepare(argparse.Namespace(source=str(sources[0])))
    finally:
        for mount in reversed(mounts):
            run(["/usr/bin/hdiutil", "detach", mount])


def proxy_env(port, profile):
    env = dict(os.environ)
    url = f"socks5://127.0.0.1:{port}"
    for key in ("AG_LS_PROXY", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        env[key] = url
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost,::1"
    return env


def private_log(path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    os.fchmod(fd, 0o600)
    return os.fdopen(fd, "ab")


@contextlib.contextmanager
def tunnel(config):
    port = config["socks_port"]
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError as exc:
            raise Error("Порт SOCKS занят; существующий процесс не будет использован или остановлен.") from exc
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    log_path = STATE / "ssh.log"
    if log_path.is_symlink():
        raise Error("SSH log является симлинком.")
    with private_log(log_path) as log:
        proc = subprocess.Popen(ssh_base(config["ssh_alias"]) + ["-N", "-D", f"127.0.0.1:{port}", config["ssh_alias"]],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log, start_new_session=True)
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise Error(f"SSH не подключился. Локальный журнал: {log_path}")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2) as connection:
                        connection.sendall(b"\x05\x01\x00")
                        if connection.recv(2) == b"\x05\x00" and proc.poll() is None:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise Error("Туннель не начал слушать порт за 15 секунд.")
            yield proc
        finally:
            stop_owned(proc)


def stop_owned(proc):
    if proc.poll() is None:
        try:
            proc.terminate()
        except ProcessLookupError:
            return
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except ProcessLookupError:
                return
            proc.wait(timeout=3)


def trace(port):
    result = run(["/usr/bin/curl", "--fail", "--silent", "--show-error", "--max-time", "20",
                  "--socks5-hostname", f"127.0.0.1:{port}", "https://www.cloudflare.com/cdn-cgi/trace"])
    fields = dict(line.split("=", 1) for line in result.stdout.decode().splitlines() if "=" in line)
    return {k: fields.get(k) for k in ("loc", "warp", "tls")}


def doctor(args):
    mac_only()
    c = load_config()
    checks = {"configured": True, "version": VERSION, "app_exists": Path(c["app"]).exists()}
    if checks["app_exists"]:
        run(["/usr/bin/codesign", "--verify", "--deep", "--strict", c["app"]])
        receipt = json.loads((STATE / "installation.json").read_text())
        checks["copy_signature_valid"] = True
        checks["installed_ls_matches_receipt"] = digest(Path(c["app"]) / LS_REL) == receipt["patched_ls_sha256"]
        if not checks["installed_ls_matches_receipt"]:
            raise Error("Установленный language_server изменился после установки.")
    if args.network:
        with tunnel(c):
            checks["egress"] = trace(c["socks_port"])
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    if not checks["app_exists"]:
        raise Error("Сначала выполните prepare или fetch.")


def launch(args):
    mac_only()
    import fcntl
    c = load_config()
    app = Path(c["app"])
    executable = app / "Contents/MacOS/Antigravity"
    receipt = json.loads((STATE / "installation.json").read_text())
    if digest(app / LS_REL) != receipt["patched_ls_sha256"]:
        raise Error("Копия изменилась. Повторная проверка/установка необходима.")
    run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app])
    lock_path = STATE / "launcher.lock"
    if lock_path.is_symlink():
        raise Error("Файл блокировки является симлинком.")
    with lock_path.open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Error("TeoGravity уже запущен этим launcher.") from exc
        profile = Path(c["profile"])
        profile.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tunnel(c) as ssh:
            print("Туннель проверен:", json.dumps(trace(c["socks_port"]), ensure_ascii=False), flush=True)
            with private_log(STATE / "app.log") as log:
                proc = subprocess.Popen([str(executable), f"--user-data-dir={profile}"], env=proxy_env(c["socks_port"], profile),
                                        stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
                print("TeoGravity запущен. Закройте приложение или нажмите Ctrl+C для остановки своего туннеля.", flush=True)
                try:
                    while proc.poll() is None:
                        if ssh.poll() is not None:
                            raise Error("SSH-туннель завершился; запущенная нами копия будет остановлена.")
                        time.sleep(0.5)
                finally:
                    stop_owned(proc)


def main():
    # Closing the launcher terminal must clean up only its own child processes.
    def interrupted(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    parser = argparse.ArgumentParser(description="TeoGravity — локальная копия Antigravity + собственный VPS")
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="action", required=True)
    cfg = sub.add_parser("configure", help="Сохранить alias своего VPS локально")
    cfg.add_argument("--ssh-alias", required=True)
    cfg.add_argument("--port", type=int, default=18935)
    cfg.add_argument("--replace", action="store_true")
    cfg.set_defaults(func=configure)
    prep = sub.add_parser("prepare", help="Создать копию из официального Antigravity 2.35.2 arm64")
    prep.add_argument("--source", default="/Applications/Antigravity.app")
    prep.set_defaults(func=prepare)
    sub.add_parser("fetch", help="Скачать закреплённый официальный DMG и подготовить копию").set_defaults(func=fetch)
    doc = sub.add_parser("doctor", help="Проверить локальную установку")
    doc.add_argument("--network", action="store_true", help="Также проверить SSH и страну выхода")
    doc.set_defaults(func=doctor)
    sub.add_parser("launch", help="Запустить копию и её SSH-туннель").set_defaults(func=launch)
    args = parser.parse_args()
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\nTeoGravity остановлен.")
    except (Error, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"TeoGravity: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
