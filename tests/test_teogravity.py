import argparse
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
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


class ConfigTests(unittest.TestCase):
    def test_next_config_does_not_replace_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            def configure(*flags):
                subprocess.run([sys.executable, str(tg.ROOT / "teogravity.py"), *flags,
                                "configure", "--ssh-alias", "test-vps"], check=True,
                               env=dict(os.environ, HOME=tmp), capture_output=True)

            configure()
            stable = next(Path(tmp).rglob("config.json"))
            before = stable.read_bytes()
            configure("--next")
            self.assertEqual(stable.read_bytes(), before)
            [preview] = set(Path(tmp).rglob("config.json")) - {stable}
            old, new = json.loads(before), json.loads(preview.read_bytes())
            self.assertEqual((old["socks_port"], new["socks_port"]), (18935, 18936))
            if sys.platform == "darwin":
                self.assertNotEqual(old["app"], new["app"])
                self.assertNotEqual(old["profile"], new["profile"])

    def test_next_pins_and_runtime_homes_are_separate(self):
        self.assertEqual((tg.manifest()["version"], tg.cli_spec()["version"]), ("2.41.2", "1.5.19"))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tg, "NEXT", True), \
                mock.patch.object(tg, "STATE", Path(tmp)):
            self.assertEqual((tg.manifest()["version"], tg.cli_spec()["version"]), ("2.41.2", "1.5.32"))
            cli = tg.cli_environment(18936)
            desktop = tg.proxy_env(18936, Path(tmp) / "profile")
            self.assertEqual(Path(cli["HOME"]), Path(tmp) / "cli-home")
            self.assertEqual(Path(desktop["HOME"]), Path(tmp) / "desktop-home")
            self.assertEqual(cli["HTTPS_PROXY"], "socks5://127.0.0.1:18936")
            self.assertNotIn("AG_LS_PROXY", cli)

    @mock.patch.object(tg, "NEXT", True)
    @mock.patch.object(sys, "platform", "darwin")
    @mock.patch.dict(os.environ, CFFIXED_USER_HOME="/temporary-home")
    def test_next_keeps_macos_keychain_lookup_on_system_home(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tg, "STATE", Path(tmp)):
            for env in (tg.cli_environment(18936), tg.proxy_env(18936, Path(tmp) / "profile")):
                self.assertNotIn("CFFIXED_USER_HOME", env)
                self.assertEqual(Path(env["HOME"]).parent, Path(tmp))
            self.assertEqual(os.environ["CFFIXED_USER_HOME"], "/temporary-home")

    def test_desktop_update_preference_is_scoped_to_managed_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "profile"
            path = profile / "app_storage.json"
            tg.prepare_desktop_profile(profile, None)
            self.assertFalse(path.exists())
            original = {"autoCheckForUpdates": "true", "projectsGroupBy": "project"}
            tg.atomic_json(path, original)
            tg.prepare_desktop_profile(profile, None)
            self.assertEqual(json.loads(path.read_text()), original)
            with mock.patch.object(tg, "NEXT", True):
                tg.prepare_desktop_profile(profile, None)
                self.assertEqual(json.loads(path.read_text()), dict(original, autoCheckForUpdates="false"))
                with mock.patch.object(tg, "atomic_json") as write:
                    tg.prepare_desktop_profile(profile, None)
                    write.assert_not_called()
            promoted = Path(tmp) / "promoted"
            tg.prepare_desktop_profile(promoted, Path(tmp) / "desktop-home")
            self.assertEqual(json.loads((promoted / path.name).read_text()), {"autoCheckForUpdates": "false"})

    @mock.patch.object(tg, "NEXT", True)
    def test_desktop_update_preference_refuses_corrupt_or_linked_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            path = profile / "app_storage.json"
            for content in ("[", "[]"):
                path.write_text(content)
                with self.assertRaises((ValueError, tg.Error)):
                    tg.prepare_desktop_profile(profile, None)
                self.assertEqual(path.read_text(), content)
            other = path.rename(profile / "other.json")
            path.symlink_to(other)
            with self.assertRaises(tg.Error):
                tg.prepare_desktop_profile(profile, None)
            self.assertEqual(other.read_text(), "[]")

    def test_next_rejects_redirect_to_stable(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, HOME=tmp):
            stable, _, _ = tg.installation_paths(False)
            preview, _, _ = tg.installation_paths(True)
            stable.mkdir(parents=True)
            preview.symlink_to(stable, target_is_directory=True)
            result = subprocess.run([sys.executable, str(tg.ROOT / "teogravity.py"), "--next",
                                     "configure", "--ssh-alias", "test-vps"], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Симлинк", result.stderr)
            self.assertFalse((stable / "config.json").exists())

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
    @mock.patch.object(tg, "run")
    def test_notification_routing_skips_running_or_linked_previews(self, run):
        import fcntl
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(Path, "home", return_value=Path(tmp)):
            preview, _, app = tg.installation_paths(True)
            trial = tg.updates_root().with_name("TeoGravity Trial")
            for state in (preview, trial):
                state.mkdir(parents=True)
                (state / "launcher.lock").touch()
                (state / "installation.json").write_text("{}")
            app.mkdir(parents=True)
            versioned = tg.desktop_path({"app": str(app)})
            versioned.mkdir()
            stable = tg.desktop_path({"app": str(tg.installation_paths(False)[2])})
            stable.mkdir()
            other = trial / "TeoGravity.app"
            other.symlink_to(app, target_is_directory=True)
            with mock.patch.object(tg, "LSREGISTER", Path(sys.executable)):
                with (preview / "launcher.lock").open() as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    tg.unregister_idle_previews()
                    run.assert_not_called()
                tg.unregister_idle_previews()
                self.assertEqual([call.args[0][1:] for call in run.call_args_list], [["-u", versioned], ["-u", app]])
                other.unlink()
                other.mkdir()
                run.reset_mock()
                tg.unregister_idle_previews()
                self.assertEqual([call.args[0][2] for call in run.call_args_list], [versioned, app, other])
                run.side_effect = tg.Error("lsregister: failed to scan: -10814")
                with mock.patch("sys.stderr") as stderr:
                    tg.unregister_idle_previews()
                    stderr.write.assert_not_called()

    def test_primary_cli_is_plain_interactive_without_agent_or_print(self):
        self.assertEqual(tg.cli_command(Path("/official/agy"), []), ["/official/agy"])
        self.assertEqual(tg.cli_command(Path("/official/agy"), ["--", "--effort", "medium"]), ["/official/agy", "--effort", "medium"])

    def test_continuing_a_conversation_passes_to_cli(self):
        for args in (["--continue"], ["-c"], ["--resume=id"], ["--conversation", "id"], ["-rid"]):
            with self.subTest(args=args):
                self.assertEqual(tg.cli_command(Path("/official/agy"), args), ["/official/agy", *args])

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


if __name__ == "__main__":
    unittest.main()
