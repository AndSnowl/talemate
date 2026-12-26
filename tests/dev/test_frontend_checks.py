"""Runs the frontend's node-only logic checks (talemate_frontend/checks/)
through pytest, so the plain suite covers them without a browser or a JS
test runner. Skips outside an environment with node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

_FRONTEND_DIR = Path(__file__).resolve().parents[2] / "talemate_frontend"


@pytest.mark.skipif(not shutil.which("node"), reason="node is not on PATH")
def test_session_checks():
    result = subprocess.run(
        ["node", "checks/session.check.mjs"],
        cwd=_FRONTEND_DIR,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, (
        f"stdout:\n{result.stdout}\n\nstderr:\n{result.stderr}"
    )
    assert "ok " in result.stdout, (
        f"stdout:\n{result.stdout}\n\nstderr:\n{result.stderr}"
    )
