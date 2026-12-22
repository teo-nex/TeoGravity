import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock

import teogravity as tg


class PatchTests(unittest.TestCase):
    def test_exact_known_signature_counts_only(self):
        spec = tg.manifest()
        count = spec["expected_rewrites"]["ineligible"]
        source = b"\x00".join([b"ineligible"] * count) + b"https_proxy"
        result = tg.patch_bytes(source)
        self.assertEqual(len(result), len(source))
        self.assertEqual(result.count(b"inexigible"), count)
        self.assertEqual(result.count(b"AG_LS_PROXY"), 1)
        self.assertNotIn(b"ineligible", result)

    def test_unknown_or_partial_build_refused(self):
        spec = tg.manifest()
        count = spec["expected_rewrites"]["ineligible"]
        for source in (b"ineligible", b"ineligible" * (count + 1) + b"https_proxy",
                       b"ineligible" * count, b"ineligible" * count + b"https_proxy" * 2,
                       b"ineligible" * count + b"https_proxy" + b"AG_LS_PROXY"):
            with self.subTest(source=len(source)), self.assertRaises(tg.Error):
                tg.patch_bytes(source)

    def test_new_build_has_its_own_destination(self):
        old = Path("/apps/TeoGravity.app")
        self.assertEqual(tg.desktop_path({"app": str(old)}), old.with_name(f"TeoGravity-{tg.manifest()['version']}.app"))

    def test_modified_source_refused_even_with_matching_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "Antigravity.app"
            (source / "Contents").mkdir(parents=True)
            (source / "Contents/Info.plist").write_bytes(plistlib.dumps({
                "CFBundleShortVersionString": tg.manifest()["version"], "CFBundleIdentifier": "com.google.antigravity"}))
            with mock.patch.object(tg, "run"), mock.patch.object(tg, "digest", return_value="wrong"):
                with self.assertRaisesRegex(tg.Error, "SHA-256"):
                    tg.verify_original(source, tg.manifest())

    def test_google_requirement_passed_inline_to_codesign(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "Antigravity.app"
            (source / "Contents").mkdir(parents=True)
            (source / "Contents/Info.plist").write_bytes(plistlib.dumps({
                "CFBundleShortVersionString": tg.manifest()["version"], "CFBundleIdentifier": "com.google.antigravity"}))
            spec = tg.manifest()
            with mock.patch.object(tg, "run") as run, mock.patch.object(tg, "digest", return_value=spec["language_server_sha256"]):
                tg.verify_original(source, spec)
                requirement = run.call_args_list[1].args[0]
                self.assertTrue(any(arg.startswith("-R=anchor apple") for arg in requirement))
                self.assertTrue(any("EQHXZ8M8AV" in arg for arg in requirement))

    def test_non_google_source_refused_before_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "Fake.app"
            (source / "Contents").mkdir(parents=True)
            (source / "Contents/Info.plist").write_bytes(plistlib.dumps({
                "CFBundleShortVersionString": tg.manifest()["version"], "CFBundleIdentifier": "other"}))
            with mock.patch.object(tg, "run") as run:
                with self.assertRaises(tg.Error):
                    tg.verify_original(source, tg.manifest())
                run.assert_not_called()


class CliPatchTests(unittest.TestCase):
    def test_cli_patch_applies_every_instruction_and_restores(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "agy"
            original = bytearray(b"\x11" * 64)
            for offset in (8, 32):
                original[offset:offset + 4] = bytes.fromhex("80 79 08 00")
            patched = bytearray(original)
            for offset in (8, 32):
                patched[offset:offset + 4] = bytes.fromhex("48 85 c9 90")
            (root / "supported-builds.json").write_text(json.dumps({"cli-patch-linux-x64": [{
                "version": "1.6.2",
                "original_sha256": hashlib.sha256(original).hexdigest(),
                "patched_sha256": hashlib.sha256(patched).hexdigest(),
                "patches": [
                    {"offset": 8, "before": "80 79 08 00", "after": "48 85 c9 90"},
                    {"offset": 32, "before": "80 79 08 00", "after": "48 85 c9 90"},
                ],
            }]}))
            binary.write_bytes(original)
            binary.chmod(0o700)
            with mock.patch.object(tg, "ROOT", root), mock.patch.object(tg.sys, "platform", "linux"):
                args = argparse.Namespace(path=str(binary), restore=False)
                tg.patch_cli(args)
                self.assertEqual(binary.read_bytes(), bytes(patched))
                self.assertEqual((root / "agy.agybak").read_bytes(), bytes(original))
                self.assertEqual(binary.stat().st_mode & 0o777, 0o700)
                args.restore = True
                tg.patch_cli(args)
                self.assertEqual(binary.read_bytes(), bytes(original))
                binary.write_bytes(b"modified")
                with self.assertRaisesRegex(tg.Error, "SHA-256"):
                    tg.patch_cli(argparse.Namespace(path=str(binary), restore=False))


class ConfigTests(unittest.TestCase):
    def test_alias_cannot_inject_flags_or_shell(self):
        for alias in ("-oProxyCommand=sh", "me@host", "$(whoami)", "a b", "a;rm", "", "../a"):
            with self.subTest(alias=alias), self.assertRaises(tg.Error):
                tg.validate_alias(alias)
        self.assertEqual(tg.validate_alias("my-vps_01.example"), "my-vps_01.example")

    def test_invalid_port(self):
        for port in (22, 0, 65536, "18935"):
            with self.assertRaises(tg.Error):
                tg.validate_port(port)

    def test_atomic_state_private_and_no_symlink_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            tg.atomic_json(path, {"value": 1})
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            tg.atomic_json(path, {"value": 2})
            link = Path(tmp) / "link"
            link.symlink_to(path)
            with self.assertRaises(tg.Error):
                tg.atomic_json(link, {"value": 99})
            self.assertEqual(json.loads(path.read_text()), {"value": 2})

    def test_configure_requires_explicit_replace(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tg, "mac_only"):
            config = Path(tmp) / "config.json"
            with mock.patch.object(tg, "CONFIG", config):
                args = argparse.Namespace(ssh_alias="my-vps", port=18935, replace=False)
                tg.configure(args)
                with self.assertRaises(tg.Error):
                    tg.configure(args)
                args.replace = True
                args.port = 18936
                tg.configure(args)
                self.assertEqual(json.loads(config.read_text())["socks_port"], 18936)

    def test_world_readable_config_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("{}")
            path.chmod(0o644)
            if os.name == "nt":
                self.skipTest("POSIX mode bits are not enforced on Windows")
            with self.assertRaises(tg.Error):
                tg.load_config(path)

    def test_private_log_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target"
            target.write_text("preserve")
            link = Path(tmp) / "log"
            link.symlink_to(target)
            if not hasattr(os, "O_NOFOLLOW"):
                self.skipTest("O_NOFOLLOW is not available on this platform")
            with self.assertRaises(OSError):
                tg.private_log(link)
            self.assertEqual(target.read_text(), "preserve")


class RuntimeTests(unittest.TestCase):
    def test_primary_cli_is_plain_interactive_without_agent_or_print(self):
        self.assertEqual(tg.cli_command(Path("/official/agy"), []), [str(Path("/official/agy"))])
        self.assertEqual(tg.cli_command(Path("/official/agy"), ["--", "--effort", "medium"]), [str(Path("/official/agy")), "--effort", "medium"])

    def test_continuing_a_conversation_passes_to_cli(self):
        for args in (["--continue"], ["-c"], ["--resume=id"], ["--conversation", "id"], ["-rid"]):
            with self.subTest(args=args):
                self.assertEqual(tg.cli_command(Path("/official/agy"), args), [str(Path("/official/agy")), *args])

    def test_custom_agent_and_per_request_headless_rejected(self):
        for args in (["--agent", "custom"], ["--agent=custom"], ["-p", "hi"], ["-phi"],
                     ["--print=hi"], ["--prompt", "hi"], ["--remote-agent"], ["acp"]):
            with self.subTest(args=args), self.assertRaises(tg.Error):
                tg.cli_command(Path("/official/agy"), args)

    def test_cli_environment_does_not_fall_back_to_external_api(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "dummy", "OPENAI_BASE_URL": "https://example.invalid"}):
            env = tg.cli_environment(18935)
        self.assertNotIn("GEMINI_API_KEY", env)
        self.assertNotIn("OPENAI_BASE_URL", env)
        self.assertNotIn("AG_LS_PROXY", env)
        self.assertEqual(env["AGY_CLI_DISABLE_AUTO_UPDATE"], "true")
        self.assertEqual(env["HTTPS_PROXY"], "socks5://127.0.0.1:18935")

    def test_official_cli_tampering_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tg, "STATE", Path(tmp)):
            (Path(tmp)/"cli").mkdir()
            (Path(tmp)/"cli/agy").write_bytes(b"altered")
            (Path(tmp)/"cli-installation.json").write_text(json.dumps({"sha256": "wrong", "archive_sha512": tg.cli_spec()["sha512"]}))
            with mock.patch.object(tg, "run") as run, self.assertRaises(tg.Error):
                tg.verify_cli()
            run.assert_not_called()

    def test_process_environment_only_and_local_bypass(self):
        before = dict(os.environ)
        env = tg.proxy_env(18935, Path("/tmp/test-profile"))
        self.assertEqual(dict(os.environ), before)
        self.assertEqual(env["AG_LS_PROXY"], "socks5://127.0.0.1:18935")
        self.assertEqual(env["HTTPS_PROXY"], env["https_proxy"])
        self.assertEqual(env["NO_PROXY"], "127.0.0.1,localhost,::1")

    def test_ssh_policy_requires_verified_host_and_no_password(self):
        command = tg.ssh_base("my-vps")
        self.assertIn("StrictHostKeyChecking=yes", command)
        self.assertIn("BatchMode=yes", command)
        self.assertIn("ExitOnForwardFailure=yes", command)
        self.assertNotIn("StrictHostKeyChecking=no", command)

    def test_cleanup_only_given_live_process(self):
        process = mock.Mock()
        process.poll.return_value = None
        tg.stop_owned(process)
        process.terminate.assert_called_once()
        process.kill.assert_not_called()

    def test_cleanup_does_not_signal_finished_process(self):
        process = mock.Mock()
        process.poll.return_value = 0
        tg.stop_owned(process)
        process.terminate.assert_not_called()
        process.kill.assert_not_called()

    def test_cleanup_forces_only_owned_unresponsive_process(self):
        process = mock.Mock()
        process.poll.return_value = None
        process.wait.side_effect = [subprocess.TimeoutExpired("child", 8), 0]
        tg.stop_owned(process)
        process.terminate.assert_called_once()
        process.kill.assert_called_once()

    def test_busy_port_prevents_ssh_start(self):
        import socket
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            config = {"socks_port": listener.getsockname()[1], "ssh_alias": "my-vps"}
            with mock.patch.object(tg.subprocess, "Popen") as popen:
                with self.assertRaises(tg.Error):
                    with tg.tunnel(config):
                        self.fail("Must not yield on somebody else's listener")
                popen.assert_not_called()


class CrossPlatformTests(unittest.TestCase):
    def test_cli_pins_cover_linux_and_windows(self):
        pins = json.loads((tg.ROOT / "supported-builds.json").read_text())
        for key in ("cli-linux-x64", "cli-windows-x64"):
            with self.subTest(key=key):
                self.assertEqual(pins[key]["version"], "1.6.0")
                self.assertTrue(pins[key]["official_archive_url"].startswith("https://storage.googleapis.com/"))
                self.assertEqual(len(pins[key]["sha512"]), 128)

    def test_windows_binary_name_and_state_path(self):
        with mock.patch.object(tg, "_IS_WINDOWS", True), mock.patch.dict(os.environ, {"LOCALAPPDATA": "/tmp/lad"}):
            self.assertEqual(tg.cli_binary_name(), "agy.exe")
            self.assertEqual(tg.state_path(), Path("/tmp/lad") / "teogravity")
        with mock.patch.object(tg, "_IS_WINDOWS", False), mock.patch.object(tg, "_IS_LINUX", True):
            self.assertEqual(tg.cli_binary_name(), "agy")

    def test_cli_install_windows_downloads_pe_with_sha512(self):
        fixture = b"pe-fixture-bytes"
        spec = {"version": "1.6.0", "official_archive_url": "https://storage.googleapis.com/example/agy.exe",
                "sha512": hashlib.sha512(fixture).hexdigest()}
        response = io.BytesIO(fixture)
        response.url = spec["official_archive_url"]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tg, "STATE", Path(tmp)), \
                mock.patch.object(tg, "_IS_WINDOWS", True), mock.patch.object(tg, "cli_spec", return_value=spec), \
                mock.patch.object(tg, "check_cli_platform"), mock.patch.object(tg, "verify_cli_signature"), \
                mock.patch.object(tg.urllib.request, "urlopen", return_value=response):
            tg.install_cli(None)
            binary = Path(tmp) / "cli" / "agy.exe"
            self.assertEqual(binary.read_bytes(), fixture)
            receipt = json.loads((Path(tmp) / "cli-installation.json").read_text())
            self.assertEqual(receipt["version"], "1.6.0")
            self.assertEqual(receipt["sha256"], hashlib.sha256(fixture).hexdigest())
            verify_response = io.BytesIO(fixture)
            verify_response.url = spec["official_archive_url"]
            with mock.patch.object(tg.urllib.request, "urlopen", return_value=verify_response):
                self.assertEqual(tg.verify_cli(), binary)

    def test_cli_install_refuses_bad_windows_sha512(self):
        fixture = b"pe-fixture-bytes"
        spec = {"version": "1.6.0", "official_archive_url": "https://storage.googleapis.com/example/agy.exe",
                "sha512": "0" * 128}
        response = io.BytesIO(fixture)
        response.url = spec["official_archive_url"]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tg, "STATE", Path(tmp)), \
                mock.patch.object(tg, "_IS_WINDOWS", True), mock.patch.object(tg, "cli_spec", return_value=spec), \
                mock.patch.object(tg, "check_cli_platform"), mock.patch.object(tg, "verify_cli_signature"), \
                mock.patch.object(tg.urllib.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(tg.Error, "SHA-512"):
                tg.install_cli(None)
            self.assertFalse((Path(tmp) / "cli" / "agy.exe").exists())

    def test_doctor_on_linux_reports_cli_without_codesign(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tg, "STATE", Path(tmp)), \
                mock.patch.object(tg.sys, "platform", "linux"), mock.patch.object(tg, "_IS_WINDOWS", False), \
                mock.patch.object(tg, "cli_spec", return_value={"version": "1.6.0"}), \
                mock.patch.object(tg, "verify_cli", return_value=Path(tmp) / "cli/agy"):
            (Path(tmp) / "cli").mkdir()
            (Path(tmp) / "cli/agy").write_bytes(b"x")
            config = Path(tmp) / "config.json"
            tg.atomic_json(config, {"ssh_alias": "my-vps", "socks_port": 18935})
            args = argparse.Namespace(network=False, ssh_config=None)
            with mock.patch.object(tg, "load_config", return_value={"ssh_alias": "my-vps", "socks_port": 18935}):
                tg.doctor(args)


if __name__ == "__main__":
    unittest.main()
