import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts.default_agent_guard import decision

ROOT = Path(__file__).resolve().parent.parent


class AgentQuotaGuardTests(unittest.TestCase):
    def invoke(self, *names):
        return {"toolCall": {"name": "invoke_subagent", "args": {
            "Subagents": [{"TypeName": name, "Prompt": "Task", "Role": "Review"} for name in names]}}}

    def test_builtin_roles_use_normal_permissions(self):
        self.assertEqual(decision(self.invoke("self", "research", "browser")), {"decision": "allow"})

    def test_builtin_image_generator_allowed(self):
        self.assertEqual(decision(self.invoke("image-generator")), {"decision": "allow"})
        self.assertEqual(decision(self.invoke("research-google")), {"decision": "allow"})
        self.assertEqual(decision(self.invoke("deepagent")), {"decision": "allow"})
        self.assertEqual(decision(self.invoke("review-agent")), {"decision": "allow"})

    def test_flat_type_name_fallback(self):
        payload = {"toolCall": {"name": "invoke_subagent", "args": {"TypeName": "self"}}}
        self.assertEqual(decision(payload), {"decision": "allow"})
        payload = {"toolCall": {"name": "invoke_subagent", "args": {"TypeName": "custom-agent"}}}
        self.assertEqual(decision(payload)["decision"], "deny")

    def test_one_custom_agent_blocks_the_entire_batch(self):
        for names in [("flutter_a11y_agent",), ("research", "plugin:review"), ("default",), ("self ",),
                      ("research", "image-generator-x")]:
            with self.subTest(names=names):
                self.assertEqual(decision(self.invoke(*names))["decision"], "deny")

    def test_custom_creation_and_unknown_shapes_denied(self):
        for payload in [{"toolCall": {"name": "define_subagent", "args": {"name": "reviewer"}}},
                        {}, None, self.invoke(), {"toolCall": {"name": "invoke_subagent", "args": {}}}]:
            with self.subTest(payload=payload):
                self.assertEqual(decision(payload)["decision"], "deny")

    def test_registered_command_blocks_real_stdin_payload(self):
        config = json.loads((ROOT / ".agents/hooks.json").read_text())
        self.assertIs(config["teogravity-default-agents"]["enabled"], False)
        handler = config["teogravity-default-agents"]["PreToolUse"][0]
        self.assertEqual(handler["matcher"], "^(invoke_subagent|define_subagent)$")
        for payload in [json.dumps(self.invoke("flutter_a11y_agent")), "invalid JSON"]:
            result = subprocess.run([sys.executable, str(ROOT / "scripts/default_agent_guard.py")],
                                    input=payload, text=True, capture_output=True, check=True, cwd=ROOT)
            self.assertEqual(json.loads(result.stdout)["decision"], "deny")
            self.assertEqual(result.stderr, "")
