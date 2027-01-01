"""Node for Windows gets pipes that a program in an AppContainer may make, and loses the signature that no longer holds."""

import pytest

from pm.packages import rename_node_pipes

_USUAL, _LOCAL = b"\\\\?\\pipe\\uv\\%llu-%lu\0", b"\\\\.\\pipe\\LOCAL\\%llu\0\0"
_HEADER, _ENTRY = 0x80, 0x80 + 24 + 112 + 4 * 8


def _program(text: bytes, signature: bytes) -> bytes:
    data = bytearray(1024)
    data[0x3C:0x40] = _HEADER.to_bytes(4, "little")
    data[600:600 + len(text)] = text
    if signature:
        data[_ENTRY:_ENTRY + 8] = len(data).to_bytes(4, "little") + len(signature).to_bytes(4, "little")
    return bytes(data) + signature


@pytest.mark.parametrize("signature", [b"", b"signed" * 20])
def test_the_pipes_get_their_other_name(tmp_path, signature):
    node = tmp_path / "node.exe"
    node.write_bytes(_program(_USUAL, signature))
    assert rename_node_pipes(node)
    assert node.read_bytes() == _program(_LOCAL, b"")
    assert not rename_node_pipes(node)  # they have it already


@pytest.mark.parametrize("text", [b"", _USUAL + _USUAL])
def test_an_unknown_node_stays_as_it_is(tmp_path, text):
    node = tmp_path / "node.exe"
    node.write_bytes(whole := _program(text, b"signed"))
    assert not rename_node_pipes(node)
    assert node.read_bytes() == whole
