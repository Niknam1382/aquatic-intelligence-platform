from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _lint_command() -> list[str]:
    exe = shutil.which("lint-imports")
    if exe:
        return [exe, "--no-cache", "--no-logo"]
    exe_name = "lint-imports.exe" if sys.platform == "win32" else "lint-imports"
    candidate = Path(sys.executable).parent / exe_name
    if candidate.exists():
        return [str(candidate), "--no-cache", "--no-logo"]
    pytest.skip("lint-imports executable not found")


def _run_lint() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        _lint_command(),
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_import_linter_passes_current_foundation_graph():
    result = _run_lint()
    output = (result.stdout or "") + (result.stderr or "")
    assert result.returncode == 0, output
    assert "0 broken" in output


def test_forbidden_import_fails_import_linter():
    probe = ROOT / "apps" / "l1" / "identity" / "_forbidden_probe.py"
    probe.write_text(
        '"""Temporary probe: identity may only import core, audit, jobs."""\n'
        "from apps.l0.observability import services  # forbidden\n",
        encoding="utf-8",
    )
    try:
        result = _run_lint()
        assert result.returncode != 0
        output = (result.stdout or "") + (result.stderr or "")
        assert "identity" in output
        assert "observability" in output
    finally:
        if probe.exists():
            probe.unlink()
    assert _run_lint().returncode == 0
