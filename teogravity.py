#!/usr/bin/env python3
"""TeoGravity: reproducible local Antigravity copy and a user-owned SSH tunnel."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import tarfile
import time
import urllib.request
import urllib.parse

VERSION = "0.5.0"
ROOT = Path(__file__).resolve().parent
_IS_WINDOWS = os.name == "nt" or sys.platform == "win32"
_IS_LINUX = sys.platform.startswith("linux")
_IS_MAC = sys.platform == "darwin"


def state_path():
    if _IS_WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "teogravity"
    if _IS_LINUX:
        return Path.home() / ".local/state/teogravity"
    return Path.home() / "Library/Application Support/TeoGravity"


STATE = state_path()
CONFIG = STATE / "config.json"
DEFAULT_APP = Path.home() / "Applications/TeoGravity.app"
LS_REL = Path("Contents/Resources/bin/language_server")
PATCHES = ((b"ineligible", b"inexigible", "ineligible"), (b"https_proxy", b"AG_LS_PROXY", "https_proxy"))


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
        raise Error("Этот режим поддерживает только macOS Apple Silicon.")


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


def cli_spec():
    if _IS_WINDOWS:
        key = "cli-windows-x64"
    elif _IS_LINUX:
        key = "cli-linux-x64"
    else:
        key = "cli-macos-arm64"
    pins = json.loads((ROOT / "supported-builds.json").read_text())
    if key not in pins:
        raise Error(f"Официальный CLI для этой платформы не закреплён: {key}.")
    return pins[key]


def check_cli_platform():
    machine = platform.machine().lower()
    supported = (
        (sys.platform == "darwin" and machine == "arm64")
        or (sys.platform.startswith("linux") and machine in ("x86_64", "amd64"))
        or (_IS_WINDOWS and machine in ("amd64", "x86_64"))
    )
    if not supported:
        raise Error("Официальный CLI поддерживается на Linux x86_64, Windows x86_64 и macOS Apple Silicon.")


def cli_binary_name():
    return "agy.exe" if _IS_WINDOWS else "agy"


def cli_binary(state=None):
    state = STATE if state is None else state
    return state / "cli" / cli_binary_name()


def ssh_program():
    if _IS_WINDOWS:
        git = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git/usr/bin/ssh.exe"
        if git.is_file():
            return str(git)
        return shutil.which("ssh") or "ssh"
    return "/usr/bin/ssh"


def curl_program():
    if _IS_WINDOWS:
        return shutil.which("curl") or "curl"
    return "/usr/bin/curl"


def verify_cli_signature(binary):
    if sys.platform == "darwin":
        run(["/usr/bin/codesign", "--verify", "--strict", binary])
        run(["/usr/bin/codesign", "--verify", '-R=anchor apple generic and certificate leaf[subject.OU] = "EQHXZ8M8AV"', binary])


def patch_cli(args):
    """Patch only the pinned Linux x64 eligibility screen, or restore its backup."""
    if sys.platform != "linux":
        raise Error("cli-patch currently supports only the pinned Linux x64 build.")
    spec = json.loads((ROOT / "supported-builds.json").read_text())["cli-patch-linux-x64"]
    binary = Path(args.path).expanduser().absolute()
    backup = binary.with_name(binary.name + ".agybak")
    if binary.is_symlink() or not binary.is_file() or backup.is_symlink():
        raise Error("The CLI must be a regular file; CLI and backup symlinks are refused.")
    data = binary.read_bytes()
    current = hashlib.sha256(data).hexdigest()
    original_hash, patched_hash = spec["original_sha256"], spec["patched_sha256"]
    if current not in (original_hash, patched_hash):
        raise Error("Unsupported or modified CLI: SHA-256 does not match the pinned build.")
    if backup.exists() and (not backup.is_file() or digest(backup) != original_hash):
        raise Error("Existing backup is not the pinned original; refusing to overwrite it.")
    if args.restore:
        if current == original_hash:
            print("CLI is already original.")
            return
        if not backup.is_file():
            raise Error("Verified .agybak backup is required to restore the CLI.")
        replacement = backup.read_bytes()
        expected_hash = original_hash
    else:
        if current == patched_hash:
            if not backup.is_file():
                raise Error("CLI is patched but its verified .agybak backup is missing.")
            print("CLI eligibility screen is already patched.")
            return
        offset = spec["offset"]
        before, after = bytes.fromhex(spec["before"]), bytes.fromhex(spec["after"])
        if len(before) != len(after) or data[offset:offset + len(before)] != before:
            raise Error("Eligibility instruction bytes do not match; patch stopped.")
        replacement = data[:offset] + after + data[offset + len(before):]
        expected_hash = patched_hash
    if hashlib.sha256(replacement).hexdigest() != expected_hash:
        raise Error("Replacement SHA-256 does not match; CLI left unchanged.")
    if not backup.exists():
        with backup.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        shutil.copymode(binary, backup)
    if digest(backup) != original_hash:
        raise Error("Backup verification failed; CLI left unchanged.")
    fd, name = tempfile.mkstemp(prefix=".teogravity-cli-", dir=binary.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(replacement)
            stream.flush()
            os.fsync(stream.fileno())
        shutil.copymode(binary, name)
        if digest(name) != expected_hash or binary.is_symlink() or digest(binary) != current:
            raise Error("CLI changed during staging or staged verification failed.")
        os.replace(name, binary)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    print("Original CLI restored." if args.restore else "Local CLI eligibility screen patched; server eligibility is unchanged.")


def install_cli(args):
    """Install the exact unmodified official CLI; never execute a remote shell script."""
    check_cli_platform()
    spec = cli_spec()
    target_dir = STATE / "cli"
    target_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    binary = target_dir / cli_binary_name()
    if binary.exists() or binary.is_symlink():
        verify_cli()
        print("Проверенный официальный CLI уже установлен.")
        return
    with tempfile.TemporaryDirectory(prefix="install-", dir=target_dir) as tmp:
        checksum = hashlib.sha512()
        if _IS_WINDOWS:
            staged = Path(tmp) / cli_binary_name()
            with urllib.request.urlopen(spec["official_archive_url"], timeout=60) as response, staged.open("wb") as output:
                url = urllib.parse.urlsplit(response.url)
                if url.scheme != "https" or url.hostname != "storage.googleapis.com":
                    raise Error("Неожиданный адрес официального CLI.")
                for block in iter(lambda: response.read(1024 * 1024), b""):
                    checksum.update(block)
                    output.write(block)
        else:
            archive = Path(tmp) / "official.tar.gz"
            with urllib.request.urlopen(spec["official_archive_url"], timeout=60) as response, archive.open("wb") as output:
                url = urllib.parse.urlsplit(response.url)
                if url.scheme != "https" or url.hostname != "storage.googleapis.com":
                    raise Error("Неожиданный адрес официального CLI.")
                for block in iter(lambda: response.read(1024 * 1024), b""):
                    checksum.update(block)
                    output.write(block)
            staged = Path(tmp) / "agy"
            with tarfile.open(archive, "r:gz") as tar:
                member = tar.getmember("antigravity")
                if not member.isfile() or not 0 < member.size < 1024 * 1024 * 1024:
                    raise Error("Некорректный executable в архиве CLI.")
                with tar.extractfile(member) as source, staged.open("wb") as output:
                    shutil.copyfileobj(source, output)
            staged.chmod(0o700)
        if checksum.hexdigest() != spec["sha512"]:
            raise Error("SHA-512 официального CLI не совпал; установка остановлена.")
        verify_cli_signature(staged)
        receipt = {"version": spec["version"], "sha256": digest(staged), "archive_sha512": spec["sha512"],
                   "unmodified_google_binary": True}
        os.rename(staged, binary)
    atomic_json(STATE / "cli-installation.json", receipt)
    print(f"Установлен неизменённый официальный Antigravity CLI {spec['version']}.")


def verify_cli():
    binary = cli_binary()
    receipt_path = STATE / "cli-installation.json"
    if binary.is_symlink() or not binary.is_file() or not receipt_path.is_file():
        raise Error("Сначала выполните python3 teogravity.py cli-install.")
    receipt = json.loads(receipt_path.read_text())
    if receipt.get("archive_sha512") != cli_spec()["sha512"] or digest(binary) != receipt.get("sha256"):
        raise Error("Официальный CLI изменился после установки; запуск остановлен.")
    verify_cli_signature(binary)
    return binary


def cli_environment(port):
    env = proxy_env(port, None)
    # No account-token extraction, header spoofing or third-party API fallback.
    for key in ("AG_LS_PROXY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI",
                "GOOGLE_APPLICATION_CREDENTIALS", "OPENAI_API_KEY", "OPENAI_BASE_URL", "ANTHROPIC_API_KEY",
                "ANTHROPIC_BASE_URL"):
        env.pop(key, None)
    env["AGY_CLI_DISABLE_AUTO_UPDATE"] = "true"
    return env


def cli_command(binary, arguments):
    forwarded = list(arguments)
    if forwarded[:1] == ["--"]:
        forwarded.pop(0)
    # TeoGravity's primary entry is an ordinary persistent TUI, not a custom
    # agent or per-request/headless bridge. This is not a billing-rate claim.
    for value in forwarded:
        flag = value.split("=", 1)[0]
        if flag in ("--agent", "-p", "--print", "--prompt", "--remote-agent") or (value.startswith("-p") and not value.startswith("--")):
            raise Error("TeoGravity запускает обычный интерактивный CLI без --agent и headless-режима.")
    if forwarded and not forwarded[0].startswith("-"):
        raise Error("Основной запуск предназначен для интерактивного CLI, не для API/ACP-моста.")
    return [str(binary)] + forwarded


def launch_cli(args):
    check_cli_platform()
    binary = verify_cli()
    config = load_config()
    command = cli_command(binary, args.cli_args)
    with tunnel(config, ssh_config=args.ssh_config) as ssh:
        print("Официальный CLI, выход через VPS:", json.dumps(trace(config["socks_port"]), ensure_ascii=False), flush=True)
        # Inherit the actual terminal; one persistent official TUI session, no API bridge.
        proc = subprocess.Popen(command, cwd=ROOT, env=cli_environment(config["socks_port"]),
                                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        try:
            while proc.poll() is None:
                if ssh.poll() is not None:
                    raise Error("SSH завершился; запущенный нами CLI будет остановлен.")
                time.sleep(0.2)
            if proc.returncode:
                raise Error(f"Официальный CLI завершился с кодом {proc.returncode}.")
        finally:
            stop_owned(proc)


def orca(args):
    config = load_config()
    port = config["socks_port"]
    with tunnel(config, ssh_config=args.ssh_config) as ssh:
        print("Выход через VPS:", json.dumps(trace(port), ensure_ascii=False), file=sys.stderr)
        if ssh.poll() is not None:
            raise Error("SSH завершился во время проверки соединения.")
        print("Orca > Settings > Agents > Antigravity", file=sys.stderr)
        # Only print generated proxy settings, never the parent process environment.
        for key, value in proxy_settings(port).items():
            print(f"{key}={value}")
        sys.stdout.flush()
        print("Оставьте терминал открытым. Ctrl+C остановит туннель.", file=sys.stderr)
        ssh.wait()
        raise Error("SSH-туннель Orca завершился. Проверьте ssh.log перед новой сессией.")


def validate_alias(alias):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", alias):
        raise Error("Нужен простой SSH alias из ~/.ssh/config, без @, пробелов и флагов.")
    return alias


def validate_port(port):
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        raise Error("Локальный порт должен быть от 1024 до 65535.")
    return port


def ssh_base(alias):
    return [ssh_program(), "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=10", "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3"]


def configure(args):
    if not (sys.platform == "darwin" or _IS_LINUX or _IS_WINDOWS):
        mac_only()
    alias = validate_alias(args.ssh_alias)
    config = {"ssh_alias": alias, "socks_port": validate_port(args.port)}
    if sys.platform == "darwin":
        config.update(app=str(DEFAULT_APP), profile=str(STATE / "profile"))
    if CONFIG.exists() and not args.replace:
        raise Error("Конфигурация уже есть; для изменений используйте configure --replace.")
    atomic_json(CONFIG, config)
    print(f"Настройка сохранена локально: {CONFIG}")


def load_config(path=CONFIG):
    path = Path(path)
    if path.is_symlink():
        raise Error("Конфигурация должна быть обычным файлом с правами 0600.")
    if not _IS_WINDOWS and (path.stat().st_mode & 0o077 or path.stat().st_uid != os.getuid()):
        raise Error("Конфигурация должна быть обычным файлом с правами 0600.")
    c = json.loads(path.read_text())
    validate_alias(c["ssh_alias"])
    validate_port(c["socks_port"])
    if sys.platform == "darwin" and (not Path(c["app"]).is_absolute() or not Path(c["profile"]).is_absolute()):
        raise Error("Пути приложения и профиля должны быть абсолютными.")
    return c


def patch_bytes(data, spec=None):
    spec = manifest() if spec is None else spec
    expected = spec["expected_rewrites"]
    for old, new, key in PATCHES:
        count = expected.get(key)
        if len(old) != len(new) or count is None or data.count(old) != count or data.count(new):
            raise Error("Сигнатуры не совпали с проверенной сборкой. Патч остановлен.")
    for old, new, _ in PATCHES:
        data = data.replace(old, new)
    return data


def desktop_path(config):
    base = Path(config["app"])
    return base.with_name(f"{base.stem}-{manifest()['version']}.app")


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


def verify_prepared(destination, spec):
    receipt_path = STATE / "installation.json"
    if destination.is_symlink() or not destination.is_dir() or not receipt_path.is_file():
        return False
    receipt = json.loads(receipt_path.read_text())
    if receipt.get("base_version") != spec["version"] or digest(destination / LS_REL) != receipt.get("patched_ls_sha256"):
        return False
    run(["/usr/bin/codesign", "--verify", "--deep", "--strict", destination])
    return True


def prepare(args):
    mac_only()
    source = Path(args.source).expanduser().absolute()
    destination = desktop_path(load_config())
    spec = manifest()
    verify_original(source, spec)
    if destination.exists() or destination.is_symlink():
        if verify_prepared(destination, spec):
            print(f"Проверенная копия уже установлена: {destination}")
            return
        raise Error(f"{destination} уже существует. Сохраните/переименуйте её перед переустановкой.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Stage in the destination's filesystem; publish only after signature verification.
    with tempfile.TemporaryDirectory(prefix=".teogravity-", dir=destination.parent) as tmp:
        copy = Path(tmp) / "TeoGravity.app"
        run(["/usr/bin/ditto", source, copy])
        server = copy / LS_REL
        data = patch_bytes(server.read_bytes(), spec)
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
    print("Запуск: ./start-desktop.command. Войдите своим Google-аккаунтом в отдельном профиле.")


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
        actual = digest(temp)
        if Path(temp).stat().st_size != spec["dmg_size"] or ("dmg_sha256" in spec and actual != spec["dmg_sha256"]):
            raise Error("Размер или SHA-256 официального DMG не совпал.")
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


def proxy_settings(port):
    """Only these local settings are safe to export to Orca.

    >>> settings = proxy_settings(12345)
    >>> assert settings["HTTPS_PROXY"] == settings["https_proxy"] == "socks5://127.0.0.1:12345"
    >>> assert set(settings) == {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    ...                          "http_proxy", "https_proxy", "all_proxy", "no_proxy"}
    """
    url = f"socks5://127.0.0.1:{port}"
    env = dict.fromkeys(("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"), url)
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost,::1"
    return env


def proxy_env(port, profile):
    env = {**os.environ, **proxy_settings(port)}
    env["AG_LS_PROXY"] = env["HTTPS_PROXY"]
    return env


def private_log(path):
    if Path(path).is_symlink():
        raise OSError("log path is a symlink")
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    fd = os.open(path, flags, 0o600)
    if hasattr(os, "fchmod"):
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
    return os.fdopen(fd, "ab")


@contextlib.contextmanager
def tunnel(config, *, ssh_config=None):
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
        command = ssh_base(config["ssh_alias"])
        if ssh_config is not None:
            command.extend(("-F", str(ssh_config.expanduser())))
        command.extend(("-N", "-D", f"127.0.0.1:{port}", config["ssh_alias"]))
        proc = subprocess.Popen(command,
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
    result = run([curl_program(), "--fail", "--silent", "--show-error", "--max-time", "20",
                  "--noproxy", "", "--socks5-hostname", f"127.0.0.1:{port}", "https://www.cloudflare.com/cdn-cgi/trace"])
    fields = dict(line.split("=", 1) for line in result.stdout.decode().splitlines() if "=" in line)
    return {k: fields.get(k) for k in ("loc", "warp", "tls")}


def doctor(args):
    c = load_config()
    if sys.platform == "darwin":
        app = desktop_path(c)
        checks = {"configured": True, "version": VERSION, "app_version": manifest()["version"], "app_exists": app.exists()}
        if checks["app_exists"]:
            run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app])
            receipt = json.loads((STATE / "installation.json").read_text())
            checks["copy_signature_valid"] = True
            checks["installed_ls_matches_receipt"] = digest(app / LS_REL) == receipt["patched_ls_sha256"]
            if not checks["installed_ls_matches_receipt"]:
                raise Error("Установленный language_server изменился после установки.")
    else:
        checks = {"configured": True, "version": VERSION, "cli_version": cli_spec()["version"], "cli_exists": cli_binary().exists()}
        if checks["cli_exists"]:
            verify_cli()
            checks["cli_valid"] = True
    if args.network:
        with tunnel(c, ssh_config=getattr(args, "ssh_config", None)):
            checks["egress"] = trace(c["socks_port"])
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    if sys.platform == "darwin" and not checks["app_exists"]:
        raise Error("Сначала выполните prepare или fetch.")
    if sys.platform != "darwin" and not checks.get("cli_valid", False):
        raise Error("Сначала выполните python3 teogravity.py cli-install.")


def launch(args):
    mac_only()
    import fcntl
    c = load_config()
    app = desktop_path(c)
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
                proxy = f"socks5://127.0.0.1:{c['socks_port']}"
                command = [str(executable), f"--user-data-dir={profile}", f"--proxy-server={proxy}"]
                proc = subprocess.Popen(command, env=proxy_env(c["socks_port"], profile),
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
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, interrupted)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, interrupted)
    parser = argparse.ArgumentParser(description="TeoGravity — локальная копия Antigravity + собственный VPS")
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="action", required=True)
    cfg = sub.add_parser("configure", help="Сохранить alias своего VPS локально")
    cfg.add_argument("--ssh-alias", required=True)
    cfg.add_argument("--port", type=int, default=18935)
    cfg.add_argument("--replace", action="store_true")
    cfg.set_defaults(func=configure)
    prep = sub.add_parser("prepare", help="Создать копию из закреплённого Antigravity App arm64")
    prep.add_argument("--source", default="/Applications/Antigravity.app")
    prep.set_defaults(func=prepare)
    sub.add_parser("fetch", help="Скачать закреплённый официальный DMG и подготовить копию").set_defaults(func=fetch)
    doc = sub.add_parser("doctor", help="Проверить локальную установку")
    doc.add_argument("--network", action="store_true", help="Также проверить SSH и страну выхода")
    doc.add_argument("--ssh-config", type=Path, help="Использовать отдельный файл конфигурации OpenSSH")
    doc.set_defaults(func=doctor)
    sub.add_parser("launch", help="Запустить копию и её SSH-туннель").set_defaults(func=launch)
    sub.add_parser("cli-install", help="Установить закреплённый неизменённый официальный CLI").set_defaults(func=install_cli)
    patch = sub.add_parser("cli-patch", help="Patch the pinned Linux x64 CLI eligibility screen")
    patch.add_argument("--path", required=True, help="Path to the installed Linux x64 agy executable")
    patch.add_argument("--restore", action="store_true", help="Restore the verified .agybak original")
    patch.set_defaults(func=patch_cli)
    cli = sub.add_parser("cli", help="Прямой запуск официального CLI через свой VPS")
    cli.add_argument("--ssh-config", type=Path, help="Использовать отдельный файл конфигурации OpenSSH")
    cli.add_argument("cli_args", nargs=argparse.REMAINDER, help="Аргументы agy после --")
    cli.set_defaults(func=launch_cli)
    orca_cmd = sub.add_parser("orca", help="Поднять SSH-туннель для Antigravity в Orca и вывести настройки агента")
    orca_cmd.add_argument("--ssh-config", type=Path, help="Использовать отдельный файл конфигурации OpenSSH")
    orca_cmd.set_defaults(func=orca)
    args = parser.parse_args()
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\nTeoGravity остановлен.", file=sys.stderr if args.action == "orca" else sys.stdout)
    except (Error, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"TeoGravity: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
