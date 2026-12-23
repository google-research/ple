
"""Tests for the P7 run_python tool."""

import asyncio
import shlex
import subprocess
import sys

import pytest

from ple_core.tools.python_exec import run_python


class FakeBridge:
    """A small local bridge for testing Python execution."""

    def __init__(self, directory):
        self.directory = directory

    async def write_file(self, path, content):
        file_path = self.directory / path
        file_path.write_text(content, encoding="utf-8")
        return len(content.encode("utf-8"))

    async def exec(self, command, timeout_sec=120):
        parts = shlex.split(command)

        # Handle temporary-file cleanup.
        if parts[0] == "rm":
            for name in parts[3:]:
                path = self.directory / name
                if path.exists():
                    path.unlink()
            return {
                "exit_code": 0,
                "output": "",
                "timed_out": False,
            }

        # Run Python using the current test interpreter.
        try:
            result = subprocess.run(
                [sys.executable, *parts[2:]],
                cwd=self.directory,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )

            return {
                "exit_code": result.returncode,
                "output": result.stdout + result.stderr,
                "timed_out": False,
            }

        except subprocess.TimeoutExpired as exc:
            output = exc.stdout or ""
            error = exc.stderr or ""

            if isinstance(output, bytes):
                output = output.decode("utf-8", errors="replace")
            if isinstance(error, bytes):
                error = error.decode("utf-8", errors="replace")

            return {
                "exit_code": 124,
                "output": output + error,
                "timed_out": True,
            }


def test_run_python_success(tmp_path):
    bridge = FakeBridge(tmp_path)

    result = asyncio.run(
        run_python(
            bridge,
            "print(10 + 20)",
        )
    )

    assert "exit code: 0" in result
    assert "30" in result
    assert list(tmp_path.glob(".ple_run_python_*.py")) == []


def test_run_python_error(tmp_path):
    bridge = FakeBridge(tmp_path)

    result = asyncio.run(
        run_python(
            bridge,
            'raise ValueError("Something went wrong")',
        )
    )

    assert "exit code: 1" in result
    assert "ValueError" in result


def test_run_python_timeout(tmp_path):
    bridge = FakeBridge(tmp_path)

    result = asyncio.run(
        run_python(
            bridge,
            "import time\ntime.sleep(3)",
            timeout_sec=1,
        )
    )

    assert "timed out" in result


def test_run_python_empty_code(tmp_path):
    bridge = FakeBridge(tmp_path)

    with pytest.raises(ValueError, match="cannot be empty"):
        asyncio.run(run_python(bridge, ""))


def test_run_python_invalid_timeout(tmp_path):
    bridge = FakeBridge(tmp_path)

    with pytest.raises(ValueError, match="must be an integer"):
        asyncio.run(
            run_python(bridge, "print('Hello')", timeout_sec="30")
        )
