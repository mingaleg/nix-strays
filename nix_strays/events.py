"""The probe's events (mirrors bpf/event.h)."""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import BinaryIO

MAX_ANCESTORS = 24
FILENAME_LEN = 256
ARGS_LEN = 4096
ENV_LEN = 24576

PROC = struct.Struct("=QII")
HEAD = struct.Struct("=IIII")
FIXED = PROC.size * (1 + MAX_ANCESTORS) + HEAD.size + FILENAME_LEN + ARGS_LEN

Proc = tuple[int, int]  # pid, start time


@dataclass
class Exec:
    proc: Proc
    ancestors: list[Proc]  # nearest first
    filename: str
    argv: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)


def _strings(raw: bytes) -> list[str]:
    return [s.decode(errors="replace") for s in raw.split(b"\0")[:-1]]


def parse(data: bytes) -> Exec:
    start, pid, _ = PROC.unpack_from(data)
    off = PROC.size
    _loginuid, n_ancestors, args_len, env_len = HEAD.unpack_from(data, off)
    off += HEAD.size
    ancestors = []
    for i in range(n_ancestors):
        a_start, a_pid, _ = PROC.unpack_from(data, off + i * PROC.size)
        ancestors.append((a_pid, a_start))
    off += MAX_ANCESTORS * PROC.size
    filename = data[off : off + FILENAME_LEN].split(b"\0", 1)[0].decode(errors="replace")
    off += FILENAME_LEN
    argv = _strings(data[off : off + args_len])
    env = dict(s.split("=", 1) for s in _strings(data[FIXED : FIXED + env_len]) if "=" in s)
    return Exec((pid, start), ancestors, filename, argv, env)


def read(stream: BinaryIO) -> Iterator[Exec]:
    while head := stream.read(4):
        (length,) = struct.unpack("=I", head)
        data = stream.read(length)
        if len(data) < length:
            return
        yield parse(data)
