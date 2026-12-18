"""High-signal secret scanner for repository files.

Scans tracked and untracked non-ignored files (git ls-files). Exits 1 when a
credential-like value is found. Does not scan .env (ignored), lockfiles,
built static assets, or historical reports.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_FILES = {"uv.lock", "package-lock.json"}
PATTERNS = [
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("github_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("stripe_live_key", re.compile(r"\bsk_live_[0-9A-Za-z]{16,}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    (
        "generic_secret_assignment",
        re.compile(
            r"(?im)^(?:export\s+)?[A-Z0-9_]*(?:SECRET|TOKEN|API_KEY|PASSWORD)[A-Z0-9_]*"
            r"\s*=\s*(?!replace-|your-|\$|os\.environ|\"|'|\{)([^\s#'\"]{16,})$"
        ),
    ),
]


def candidate_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    files: list[Path] = []
    for line in result.stdout.splitlines():
        relative = line.strip().replace("\\", "/")
        if not relative or relative in SKIP_FILES:
            continue
        if relative == ".env.example":
            # Placeholders only; still scanned for real token patterns below.
            pass
        if relative.startswith(("docs/reports/", "static/dist/")):
            continue
        path = ROOT / relative
        if path.is_file():
            files.append(path)
    return files


def scan_file(path: Path) -> list[str]:
    try:
        data = path.read_bytes()
    except OSError:
        return []
    if b"\x00" in data[:2048] or len(data) > 2_000_000:
        return []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return []
    findings: list[str] = []
    relative = path.relative_to(ROOT).as_posix()
    is_env_example = relative == ".env.example"
    for line_number, line in enumerate(text.splitlines(), start=1):
        for name, pattern in PATTERNS:
            if is_env_example and name == "generic_secret_assignment":
                continue
            if name == "generic_secret_assignment" and (
                relative.startswith("tests/")
                or relative in {"apps/l0/core/redaction.py", "tools/scan_secrets.py"}
            ):
                continue
            if pattern.search(line):
                findings.append(f"{relative}:{line_number}: {name}")
    return findings


def main() -> int:
    findings: list[str] = []
    for path in candidate_files():
        findings.extend(scan_file(path))
    if findings:
        print("Secret scan failed:")
        for finding in findings:
            print("  " + finding)
        return 1
    print(f"Secret scan passed ({len(candidate_files())} files checked).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
