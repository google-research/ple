import asyncio
import hashlib
import shlex

import pytest

from ple_core import readers
from ple_core.readers import ifc_reader
from ple_core.readers import large_ifc


class FakeBridge:

    def __init__(self, data, corrupt=False):

        self.data = data
        self.corrupt = corrupt
        self.commands = []
        self.reads = []

        self.temporary = "/tmp/ple-ifc.ABC12345"

    async def exec(
        self,
        command,
        timeout_sec=120,
    ):

        self.commands.append(command)

        if command.startswith("stat "):

            output = str(len(self.data))

        elif command.startswith("mktemp "):

            output = self.temporary

        elif command.startswith("set -e"):

            output = (
                hashlib.sha256(
                    self.data
                ).hexdigest()
                + "  -"
            )

        elif command.startswith("rm "):

            output = ""

        else:

            raise AssertionError(command)

        return {
            "exit_code": 0,
            "output": output,
            "timed_out": False,
            "truncated": False,
        }

    async def read_file(self, path):

        self.reads.append(path)

        if path.startswith(self.temporary):

            index = int(
                path.rsplit("-", 1)[-1]
            )

            start = index * large_ifc.CHUNK_BYTES

            chunk = self.data[
                start:start + large_ifc.CHUNK_BYTES
            ]

            if self.corrupt and index == 0:

                return bytes([
                    chunk[0] ^ 1
                ]) + chunk[1:]

            return chunk

        return self.data


@pytest.fixture(autouse=True)
def small_test_limits(monkeypatch):

    monkeypatch.setattr(
        large_ifc,
        "READ_LIMIT",
        10,
    )

    monkeypatch.setattr(
        large_ifc,
        "CHUNK_BYTES",
        8,
    )

    monkeypatch.setattr(
        ifc_reader,
        "MAX_INPUT_BYTES",
        40,
    )


def test_small_ifc_uses_normal_read():

    bridge = FakeBridge(b"small")

    result = asyncio.run(
        large_ifc.read_ifc_bytes(
            bridge,
            "model.ifc",
        )
    )

    assert result == b"small"

    assert bridge.reads == ["model.ifc"]

    assert not any(
        cmd.startswith("mktemp")
        for cmd in bridge.commands
    )


def test_large_ifc_reassembles_exact_bytes():

    data = bytes(range(33))

    bridge = FakeBridge(data)

    result = asyncio.run(
        large_ifc.read_ifc_bytes(
            bridge,
            "large.ifc",
        )
    )

    assert result == data
    assert len(bridge.reads) == 5

    assert bridge.commands[-1].startswith(
        "rm -rf"
    )


def test_large_ifc_detects_corruption():

    bridge = FakeBridge(
        bytes(range(33)),
        corrupt=True,
    )

    with pytest.raises(
        RuntimeError,
        match="checksum mismatch",
    ):

        asyncio.run(
            large_ifc.read_ifc_bytes(
                bridge,
                "large.ifc",
            )
        )

    assert bridge.commands[-1].startswith(
        "rm -rf"
    )


def test_ifc_over_maximum_rejected():

    bridge = FakeBridge(bytes(41))

    with pytest.raises(
        ValueError,
        match="exceeding",
    ):

        asyncio.run(
            large_ifc.read_ifc_bytes(
                bridge,
                "huge.ifc",
            )
        )

    assert not bridge.reads


def test_ifc_path_is_shell_quoted():

    path = "folder A/model; data.ifc"

    bridge = FakeBridge(bytes(15))

    asyncio.run(
        large_ifc.read_ifc_bytes(
            bridge,
            path,
        )
    )

    first_command = shlex.split(
        bridge.commands[0]
    )

    assert first_command[-1] == path


def test_non_ifc_reader_unchanged():

    bridge = FakeBridge(b"Normal text")

    doc = asyncio.run(
        readers.read_doc(
            bridge,
            "report.txt",
        )
    )

    assert doc.text == "Normal text"

    assert bridge.reads == ["report.txt"]

    assert bridge.commands == []