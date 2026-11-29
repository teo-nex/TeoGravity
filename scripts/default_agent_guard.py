#!/usr/bin/env python3
"""Project PreToolUse guard. No network, credential access or payload logging."""
import json
import sys

BUILTINS = frozenset(("self", "research", "browser"))
# Built-in TypeNames in agy 1.5.19 besides self/research/browser: verified in the pinned
# binary (strings + reflection windows): image-generator (built-in subagent used for image
# requests), research-google, deepagent, review-agent. Custom/plugin names stay blocked.
EXTENDED_BUILTINS = BUILTINS | frozenset(("research-google", "image-generator", "deepagent", "review-agent"))
REASON = ("TeoGravity uses the default agent and built-in subagents for the standard quota rate. "
          "Put role instructions in the task prompt, AGENTS.md/GEMINI.md or skills; "
          "do not define or invoke custom/plugin agents. See Antigravity CLI issue #1890.")


def subagent_type_names(args):
    """TypeNames of the requested subagents, or None when the shape is unrecognized.

    agy 1.5.19 sends {"Subagents": [{"TypeName": ...}]} (verified via the pinned
    binary's tool schema: struct { Subagents []shared.SubagentEntry json:"Subagents" }).
    A flat {"TypeName": ...} is accepted as a defensive fallback for other builds.
    """
    if not isinstance(args, dict):
        return None
    specs = args.get("Subagents")
    if isinstance(specs, list) and specs:
        names = [spec.get("TypeName") for spec in specs if isinstance(spec, dict)]
        return names if names and all(isinstance(name, str) for name in names) else None
    name = args.get("TypeName")
    if isinstance(name, str) and name:
        return [name]
    return None


def decision(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("toolCall"), dict):
        return {"decision": "deny", "reason": "Invalid hook payload; agent type cannot be checked."}
    call = payload["toolCall"]
    if call.get("name") == "define_subagent":
        return {"decision": "deny", "reason": REASON}
    if call.get("name") != "invoke_subagent":
        return {"decision": "allow"}
    names = subagent_type_names(call.get("args"))
    if names is None or any(name not in EXTENDED_BUILTINS for name in names):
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
