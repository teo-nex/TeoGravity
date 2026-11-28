#!/usr/bin/env python3
"""Project PreToolUse guard. No network, credential access or payload logging."""
import json
import sys

BUILTINS = frozenset(("self", "research", "browser"))
REASON = ("TeoGravity uses the default agent and built-in subagents for the standard quota rate. "
          "Put role instructions in the task prompt, AGENTS.md/GEMINI.md or skills; "
          "do not define or invoke custom/plugin agents. See Antigravity CLI issue #1890.")


def decision(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("toolCall"), dict):
        return {"decision": "deny", "reason": "Invalid hook payload; agent type cannot be checked."}
    call = payload["toolCall"]
    if call.get("name") == "define_subagent":
        return {"decision": "deny", "reason": REASON}
    if call.get("name") != "invoke_subagent":
        return {"decision": "allow"}
    args = call.get("args")
    specs = args.get("Subagents") if isinstance(args, dict) else None
    if not isinstance(specs, list) or not specs or any(
        not isinstance(spec, dict) or spec.get("TypeName") not in BUILTINS for spec in specs
    ):
        return {"decision": "deny", "reason": REASON}
    # "allow" delegates to the normal permission checks; never auto-approve.
    return {"decision": "allow"}


def main():
    try:
        result = decision(json.load(sys.stdin))
    except (ValueError, TypeError):
        result = {"decision": "deny", "reason": "Invalid hook JSON; agent type cannot be checked."}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
