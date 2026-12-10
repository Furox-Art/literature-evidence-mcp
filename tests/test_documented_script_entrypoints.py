"""Documented script entrypoints must actually dispatch.

These scripts are named in docs/ as runnable commands. Their
``if __name__ == "__main__":`` guards execute nothing under coverage of
the package suite (scripts/ is outside --cov), and tests elsewhere call
``main()`` directly — so deleting a guard kept the whole suite green
while the documented command silently exited 0 doing nothing. These
tests spawn each script for real: argparse scripts must print usage on
``--help``; the microbenchmark script must print its metrics JSON.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

ARGPARSE_SCRIPTS = [
    "scripts/evaluation/dual_track_head_to_head.py",
    "scripts/evaluation/pin_dual_track_candidate_sources.py",
    "scripts/compare_search_engines.py",
    "scripts/benchmark_roboto2.py",
]


def _env() -> dict[str, str]:
    return {
        **os.environ,
        "PYTHONPATH": str(ROOT / "src") + os.pathsep + str(ROOT),
    }


@pytest.mark.parametrize("script", ARGPARSE_SCRIPTS)
def test_argparse_script_help_dispatches(script: str) -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / script), "--help"],
        capture_output=True, text=True, timeout=60, check=False, env=_env(),
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "usage" in result.stdout.lower()


def test_benchmark_native_script_runs_and_reports() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "benchmark_native.py")],
        capture_output=True, text=True, timeout=120, check=False, env=_env(),
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "python_literal_match_us" in result.stdout
