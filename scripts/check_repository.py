#!/usr/bin/env python3
"""Bounded pre-push check: no accounts, keys, app bundles or local evidence."""
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = {
    "private key": re.compile(rb"-----BEGIN (?:OPENSSH |RSA |EC |DSA )?PRIVATE KEY-----"),
    "provider credential": re.compile(rb"(?:user_[A-Za-z0-9]{40,}|xpl_[a-f0-9]{20,}|gm1_[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{25,})"),
    "bearer credential": re.compile(rb"Bearer\s+[A-Za-z0-9_.-]{30,}"),
    "JWT": re.compile(rb"eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}"),
    "local author path": re.compile(rb"/Users/" + b"nexcore" + rb"(?:/|\b)"),
    "author VPS alias": re.compile(b"nexcore" + b"-amnezia"),
}


def main():
    if (ROOT / ".git").exists():
        result = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT, capture_output=True, check=True)
        files = [ROOT / path.decode() for path in set(result.stdout.split(b"\0")) if path]
    else:
        files = [p for p in ROOT.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    errors = []
    for path in files:
        relative = path.relative_to(ROOT)
        if path.is_symlink() or any(part.endswith(".app") for part in relative.parts) or path.suffix in (".dmg", ".zip", ".pem", ".key", ".log"):
            errors.append((str(relative), "forbidden artifact"))
            continue
        if path.stat().st_size > 256 * 1024:
            errors.append((str(relative), "unexpectedly large file"))
            continue
        data = path.read_bytes()
        if b"\0" in data:
            errors.append((str(relative), "binary file"))
        for name, pattern in PATTERNS.items():
            if pattern.search(data):
                errors.append((str(relative), name))
    if errors:
        for path, kind in errors:
            print(f"FAIL {path}: {kind}")
        return 1
    print(f"PASS: {len(files)} repository files; no matched credentials or forbidden artifacts.")
    print("This bounded scan is not proof that every possible secret is absent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
