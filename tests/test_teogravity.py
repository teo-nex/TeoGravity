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


class DesktopTests(unittest.TestCase):
    def test_new_build_has_its_own_destination(self):
        old = Path("/apps/TeoGravity.app")
        self.assertEqual(tg.desktop_path({"app": str(old)}), old.with_name("TeoGravity-2.38.0.app"))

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
            with self.assertRaises(tg.Error):
                tg.load_config(path)

    def test_private_log_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target"
            target.write_text("preserve")
            link = Path(tmp) / "log"
            link.symlink_to(target)
            with self.assertRaises(OSError):
                tg.private_log(link)
            self.assertEqual(target.read_text(), "preserve")


class RuntimeTests(unittest.TestCase):
    def test_primary_cli_is_plain_interactive_without_agent_or_print(self):
        self.assertEqual(tg.cli_command(Path("/official/agy"), []), ["/official/agy"])
        self.assertEqual(tg.cli_command(Path("/official/agy"), ["--", "--effort", "medium"]), ["/official/agy", "--effort", "medium"])

    def test_interactive_agents_and_resume_pass_to_google(self):
        for args in (["--agent", "custom"], ["--remote-agent"], ["--resume=id"], ["-c"], ["-rid"]):
            with self.subTest(args=args):
                self.assertEqual(tg.cli_command(Path("/official/agy"), ["--"] + args), ["/official/agy", *args])

    def test_primary_entry_remains_interactive(self):
        for args in (["-p", "hi"], ["-phi"], ["--print=hi"], ["--prompt", "hi"], ["acp"]):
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

    def test_upgrade_installs_a_verified_release_alongside_the_previous_cli(self):
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w:gz") as tar:
            member = tarfile.TarInfo("antigravity")
            data = b"official cli fixture"
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
        archive.url = "https://storage.googleapis.com/example.tar.gz"
        archive.seek(0)
        spec = {"version": "2", "official_archive_url": archive.url,
                "sha512": hashlib.sha512(archive.getvalue()).hexdigest()}
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            old = state / "cli" / "agy"
            old.parent.mkdir()
            old.write_bytes(b"previous")
            with (mock.patch.object(tg, "STATE", state),
                  mock.patch.object(tg, "cli_spec", return_value=spec),
                  mock.patch.object(tg, "check_cli_platform"),
                  mock.patch.object(tg, "verify_cli_signature"),
                  mock.patch.object(tg.urllib.request, "urlopen", return_value=archive) as download):
                tg.install_cli(None)
                self.assertEqual(tg.verify_cli().read_bytes(), data)
                tg.install_cli(None)
                self.assertEqual(download.call_count, 1)
            self.assertEqual(old.read_bytes(), b"previous")

    def test_official_cli_tampering_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tg, "STATE", Path(tmp)):
            spec = tg.cli_spec()
            release = Path(tmp) / "cli" / spec["version"]
            release.mkdir(parents=True)
            (release / "agy").write_bytes(b"altered")
            (release / "receipt.json").write_text(json.dumps({
                "version": spec["version"], "sha256": "wrong", "archive_sha512": spec["sha512"]}))
            with mock.patch.object(tg, "run") as run, self.assertRaises(tg.Error):
                tg.verify_cli()
            run.assert_not_called()

    def test_process_environment_only_and_local_bypass(self):
        before = dict(os.environ)
        env = tg.proxy_env(18935, Path("/tmp/test-profile"))
        self.assertEqual(dict(os.environ), before)
        self.assertEqual(env["HTTPS_PROXY"], "socks5://127.0.0.1:18935")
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


if __name__ == "__main__":
    unittest.main()
