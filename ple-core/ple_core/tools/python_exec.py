
"""Execute Python code inside the task container (owner: P7)."""

from __future__ import annotations

import secrets
import shlex
from typing import Any


MAX_CODE_CHARS = 100_000
DEFAULT_TIMEOUT = 30
MAX_TIMEOUT = 600


async def run_python(
    bridge: Any,
    code: str,
    timeout_sec: int = DEFAULT_TIMEOUT,
) -> str:
    """Run Python code in the task container and return its output."""

    # 1. Validate the supplied Python code.
    if not isinstance(code, str) or not code.strip():
        raise ValueError("Python code cannot be empty")

    if len(code) > MAX_CODE_CHARS:
        raise ValueError(
            f"Python code is too large (maximum {MAX_CODE_CHARS} characters)"
        )

    # 2. Validate the execution timeout.
    if isinstance(timeout_sec, bool) or not isinstance(timeout_sec, int):
        raise ValueError("timeout_sec must be an integer")

    if not 1 <= timeout_sec <= MAX_TIMEOUT:
        raise ValueError(
            f"timeout_sec must be between 1 and {MAX_TIMEOUT}"
        )

    # 3. Create a unique temporary Python file.
    filename = f".ple_run_python_{secrets.token_hex(8)}.py"

    try:
        # 4. Write the supplied code into the task container.
        await bridge.write_file(filename, code)

        # 5. Execute the file using Python 3.
        command = f"python3 -u {shlex.quote(filename)}"
        result = await bridge.exec(command, timeout_sec)

        # 6. Collect the execution result.
        exit_code = result["exit_code"]
        output = result.get("output", "")
        timed_out = result.get("timed_out", False)

        status = f"exit code: {exit_code}"
        if timed_out:
            status += " (timed out)"

        return f"{status}\n{output}"

    finally:
        # 7. Remove the temporary file after execution.
        try:
            await bridge.exec(
                f"rm -f -- {shlex.quote(filename)}",
                5,
            )
        except Exception:
            pass
