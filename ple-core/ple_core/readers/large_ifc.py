"""Bounded retrieval of oversized IFC documents."""

from __future__ import annotations

import hashlib
import re
import shlex
from typing import Any

READ_LIMIT = 10_000_000
CHUNK_BYTES = 8_000_000


def _successful(result: dict) -> bool:

    return (
        result.get("exit_code") == 0
        and not result.get("timed_out", False)
        and not result.get("truncated", False)
    )


async def _exec_output(bridge, command: str) -> str:

    result = await bridge.exec(
        command,
        timeout_sec=120,
    )

    if not _successful(result):

        raise RuntimeError(
            "IFC transfer command failed: "
            + str(result.get("output", ""))[:300]
        )

    return str(result.get("output", "")).strip()


async def read_ifc_bytes(
    bridge: Any,
    path: str,
) -> bytes:

    from ple_core.readers.ifc_reader import (
        MAX_INPUT_BYTES,
    )

    # Preserve compatibility with bridges that
    # only implement ordinary file reads.
    if not callable(getattr(bridge, "exec", None)):

        return await bridge.read_file(path)

    quoted_path = shlex.quote(path)

    stat_result = await bridge.exec(
        f"stat -L -c %s -- {quoted_path}",
        timeout_sec=30,
    )

    size_text = str(
        stat_result.get("output", "")
    ).strip()

    if (
        not _successful(stat_result)
        or not size_text.isdigit()
    ):

        return await bridge.read_file(path)

    size = int(size_text)

    if size > MAX_INPUT_BYTES:

        raise ValueError(
            f"IFC file is {size} bytes, exceeding "
            f"the supported {MAX_INPUT_BYTES}-byte limit"
        )

    # Use the normal bridge operation for small files.
    if size <= READ_LIMIT:

        data = await bridge.read_file(path)

        if len(data) != size:

            raise RuntimeError(
                "IFC file size mismatch"
            )

        return data

    # Create a dedicated temporary directory.
    temporary = await _exec_output(
        bridge,
        "mktemp -d /tmp/ple-ifc.XXXXXXXX",
    )

    # Restrict cleanup to our expected temporary path.
    if not re.fullmatch(
        r"/tmp/ple-ifc\.[A-Za-z0-9]{8}",
        temporary,
    ):

        raise RuntimeError(
            "Unexpected IFC temporary directory"
        )

    quoted_prefix = shlex.quote(
        f"{temporary}/part-"
    )

    try:

        # Create bounded chunks and obtain the
        # original file's checksum.
        command = (
            "set -e\n"
            "set -o pipefail\n"
            f'test "$(stat -L -c %s -- {quoted_path})" '
            f'= "{size}"\n'
            f"head -c {size} -- {quoted_path} | "
            f"split -b {CHUNK_BYTES} -d -a 3 "
            f"- {quoted_prefix}\n"
            f"sha256sum < {quoted_path}"
        )

        checksum_output = await _exec_output(
            bridge,
            command,
        )

        checksum_parts = checksum_output.split()

        if not checksum_parts or not re.fullmatch(
            r"[a-f0-9]{64}",
            checksum_parts[0],
        ):

            raise RuntimeError(
                "Invalid IFC source checksum"
            )

        expected_checksum = checksum_parts[0]

        chunk_count = (
            size + CHUNK_BYTES - 1
        ) // CHUNK_BYTES

        buffer = bytearray()

        digest = hashlib.sha256()

        for index in range(chunk_count):

            chunk_path = (
                f"{temporary}/part-{index:03d}"
            )

            chunk = await bridge.read_file(
                chunk_path
            )

            expected_size = min(
                CHUNK_BYTES,
                size - index * CHUNK_BYTES,
            )

            if len(chunk) != expected_size:

                raise RuntimeError(
                    f"IFC chunk {index} size mismatch: "
                    f"expected {expected_size}, "
                    f"received {len(chunk)}"
                )

            buffer.extend(chunk)
            digest.update(chunk)

        if len(buffer) != size:

            raise RuntimeError(
                "Reassembled IFC size mismatch"
            )

        if digest.hexdigest() != expected_checksum:

            raise RuntimeError(
                "Reassembled IFC checksum mismatch"
            )

        return bytes(buffer)

    finally:

        # Best-effort cleanup, including after
        # a failed or interrupted transfer.
        try:

            await bridge.exec(
                "rm -rf -- "
                + shlex.quote(temporary),
                timeout_sec=30,
            )

        except Exception:

            pass