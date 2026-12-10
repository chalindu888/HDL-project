"""UART protocol v3 (docs/protocol-uart.md): 6-byte frames in both directions.

    byte  0     1     2   3   4   5
         A5   TYPE   B1  B2  B3  CHK        CHK = TYPE ^ B1 ^ B2 ^ B3

Every frame type is a small dataclass with ``to_bytes()``. ``decode()`` turns
6 bytes into the right dataclass, and ``FrameParser`` turns a byte stream
into frames, dropping bad frames and re-synchronising on the next 0xA5.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

SYNC = 0xA5
FRAME_LEN = 6
PROTOCOL_VERSION = 3
NONE = 0xFF


def checksum(type_: int, b1: int, b2: int, b3: int) -> int:
    return (type_ ^ b1 ^ b2 ^ b3) & 0xFF


def encode(type_: int, b1: int = 0, b2: int = 0, b3: int = 0) -> bytes:
    for v in (type_, b1, b2, b3):
        if not 0 <= int(v) <= 0xFF:
            raise ValueError(f"frame byte out of range: {v}")
    return bytes([SYNC, type_, b1, b2, b3, checksum(type_, b1, b2, b3)])


# --------------------------------------------------------------------------
# Frame base class
# --------------------------------------------------------------------------
@dataclass
class Frame:
    TYPE: ClassVar[int] = 0
    NAME: ClassVar[str] = "?"

    def payload(self) -> tuple[int, int, int]:  # overridden
        return (0, 0, 0)

    @classmethod
    def from_payload(cls, b1: int, b2: int, b3: int) -> "Frame":  # overridden
        return cls()

    def to_bytes(self) -> bytes:
        return encode(self.TYPE, *self.payload())


# --------------------------------------------------------------------------
# FPGA -> PC (protocol §4)
# --------------------------------------------------------------------------
@dataclass
class Heartbeat(Frame):
    TYPE: ClassVar[int] = 0x01
    NAME: ClassVar[str] = "HEARTBEAT"
    version: int = PROTOCOL_VERSION
    flags: int = 0
    scan_period: int = 255  # 100 ms units, saturated at 255; 0 = auto-advance off

    FLAG_HOST_MODE: ClassVar[int] = 0x01
    FLAG_PAUSED: ClassVar[int] = 0x02
    FLAG_EMERGENCY: ClassVar[int] = 0x04
    FLAG_WAIT_PAGE: ClassVar[int] = 0x08
    FLAG_SWITCH_DOWN: ClassVar[int] = 0x10

    @property
    def host_mode(self) -> bool:
        return bool(self.flags & self.FLAG_HOST_MODE)

    @property
    def paused(self) -> bool:
        return bool(self.flags & self.FLAG_PAUSED)

    @property
    def emergency_latched(self) -> bool:
        return bool(self.flags & self.FLAG_EMERGENCY)

    @property
    def wait_page(self) -> bool:
        return bool(self.flags & self.FLAG_WAIT_PAGE)

    @property
    def switch_down(self) -> bool:
        return bool(self.flags & self.FLAG_SWITCH_DOWN)

    def payload(self):
        return (self.version, self.flags, self.scan_period)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2, b3)


LEVEL_GROUP = 0
LEVEL_ITEM = 1


@dataclass
class Cursor(Frame):
    TYPE: ClassVar[int] = 0x02
    NAME: ClassVar[str] = "CURSOR"
    token: int = 0
    level: int = LEVEL_GROUP
    index: int = 0

    def payload(self):
        return (self.token, self.level, self.index)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2, b3)


@dataclass
class Select(Frame):
    TYPE: ClassVar[int] = 0x03
    NAME: ClassVar[str] = "SELECT"
    token: int = 0
    index: int = 0
    source: int = 0  # 0 switch, 1 onboard button

    def payload(self):
        return (self.token, self.index, self.source)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2, b3)


@dataclass
class Back(Frame):
    TYPE: ClassVar[int] = 0x04
    NAME: ClassVar[str] = "BACK"
    token: int = 0
    source: int = 0  # 0 long press, 1 BTNL

    def payload(self):
        return (self.token, self.source, 0)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2)


@dataclass
class Emergency(Frame):
    TYPE: ClassVar[int] = 0x05
    NAME: ClassVar[str] = "EMERGENCY"
    raised: int = 1  # 1 raised, 0 cleared
    source: int = 0  # 0 switch, 1 BTNR, 2 host clear

    def payload(self):
        return (self.raised, self.source, 0)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2)


SW_DOWN, SW_SHORT, SW_LONG, SW_VERY_LONG, SW_REJECTED, SW_LONG_REACHED = 1, 2, 3, 4, 5, 6
SWITCH_EVENT_NAMES = {
    SW_DOWN: "down",
    SW_SHORT: "short",
    SW_LONG: "long",
    SW_VERY_LONG: "very_long",
    SW_REJECTED: "rejected",
    SW_LONG_REACHED: "long_reached",
}


@dataclass
class Switch(Frame):
    TYPE: ClassVar[int] = 0x06
    NAME: ClassVar[str] = "SWITCH"
    event: int = SW_DOWN
    held: int = 0  # 10 ms units, 16 bit

    def payload(self):
        held = min(int(self.held), 0xFFFF)
        return (self.event, (held >> 8) & 0xFF, held & 0xFF)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, (b2 << 8) | b3)


ACK_OK, ACK_BAD_VALUE, ACK_BAD_STATE = 0, 1, 2


@dataclass
class Ack(Frame):
    TYPE: ClassVar[int] = 0x07
    NAME: ClassVar[str] = "ACK"
    command: int = 0
    status: int = ACK_OK
    echo: int = 0

    def payload(self):
        return (self.command, self.status, self.echo)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2, b3)


@dataclass
class LegacySpeak(Frame):
    TYPE: ClassVar[int] = 0x08
    NAME: ClassVar[str] = "LEGACY_SPEAK"
    msg_id: int = 0
    source: int = 0

    def payload(self):
        return (self.msg_id, self.source, 0)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2)


@dataclass
class PredictResult(Frame):
    TYPE: ClassVar[int] = 0x09
    NAME: ClassVar[str] = "PREDICT_RESULT"
    top1: int = NONE
    top2: int = NONE
    top3: int = NONE

    def payload(self):
        return (self.top1, self.top2, self.top3)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2, b3)


@dataclass
class Idle(Frame):
    TYPE: ClassVar[int] = 0x0A
    NAME: ClassVar[str] = "IDLE"
    token: int = 0

    def payload(self):
        return (self.token, 0, 0)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1)


@dataclass
class LegacyState(Frame):
    TYPE: ClassVar[int] = 0x0B
    NAME: ClassVar[str] = "LEGACY_STATE"
    state: int = 0
    cat_id: int = 0
    msg_id: int = 0

    def payload(self):
        return (self.state, self.cat_id, self.msg_id)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2, b3)


# --------------------------------------------------------------------------
# PC -> FPGA (protocol §5)
# --------------------------------------------------------------------------
@dataclass
class Ping(Frame):
    TYPE: ClassVar[int] = 0x81
    NAME: ClassVar[str] = "PING"
    nonce: int = 0

    def payload(self):
        return (self.nonce, 0, 0)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1)


@dataclass
class SetGroup(Frame):
    TYPE: ClassVar[int] = 0x82
    NAME: ClassVar[str] = "SET_GROUP"
    group: int = 0
    start: int = 0
    length: int = 1

    def payload(self):
        return (self.group, self.start, self.length)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2, b3)


@dataclass
class SetPage(Frame):
    TYPE: ClassVar[int] = 0x83
    NAME: ClassVar[str] = "SET_PAGE"
    token: int = 0
    count: int = 1
    groups: int = 0

    def payload(self):
        return (self.token, self.count, self.groups)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2, b3)


@dataclass
class SetScan(Frame):
    """v3: B1:B2 = 16-bit scan period (100 ms units, 0 = off, else 5-300), B3 = loops."""

    TYPE: ClassVar[int] = 0x84
    NAME: ClassVar[str] = "SET_SCAN"
    scan_period: int = 300
    max_loops: int = 3  # 1-9

    def payload(self):
        return ((self.scan_period >> 8) & 0xFF, self.scan_period & 0xFF, self.max_loops)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls((b1 << 8) | b2, b3)


@dataclass
class SetPress(Frame):
    TYPE: ClassVar[int] = 0x85
    NAME: ClassVar[str] = "SET_PRESS"
    accept: int = 10  # 10 ms units, 1-50
    long: int = 10  # 100 ms units, 3-30
    very_long: int = 30  # 100 ms units, >= long+5, <= 100

    def payload(self):
        return (self.accept, self.long, self.very_long)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1, b2, b3)


@dataclass
class Pause(Frame):
    TYPE: ClassVar[int] = 0x86
    NAME: ClassVar[str] = "PAUSE"
    on: int = 1

    def payload(self):
        return (self.on, 0, 0)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1)


@dataclass
class EmergencyClear(Frame):
    TYPE: ClassVar[int] = 0x87
    NAME: ClassVar[str] = "EMERGENCY_CLEAR"


@dataclass
class PredictQuery(Frame):
    TYPE: ClassVar[int] = 0x88
    NAME: ClassVar[str] = "PREDICT_QUERY"
    previous: int = 0

    def payload(self):
        return (self.previous, 0, 0)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1)


@dataclass
class SetMode(Frame):
    TYPE: ClassVar[int] = 0x89
    NAME: ClassVar[str] = "SET_MODE"
    host: int = 1

    def payload(self):
        return (self.host, 0, 0)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls(b1)


@dataclass
class SetDwell(Frame):
    """v3: B1:B2 = 16-bit first-item dwell, 100 ms units, 5-450."""

    TYPE: ClassVar[int] = 0x8A
    NAME: ClassVar[str] = "SET_DWELL"
    dwell: int = 300

    def payload(self):
        return ((self.dwell >> 8) & 0xFF, self.dwell & 0xFF, 0)

    @classmethod
    def from_payload(cls, b1, b2, b3):
        return cls((b1 << 8) | b2)


FPGA_TO_PC: dict[int, type[Frame]] = {
    c.TYPE: c
    for c in (Heartbeat, Cursor, Select, Back, Emergency, Switch, Ack, LegacySpeak,
              PredictResult, Idle, LegacyState)
}
PC_TO_FPGA: dict[int, type[Frame]] = {
    c.TYPE: c
    for c in (Ping, SetGroup, SetPage, SetScan, SetPress, Pause, EmergencyClear,
              PredictQuery, SetMode, SetDwell)
}
ALL_TYPES: dict[int, type[Frame]] = {**FPGA_TO_PC, **PC_TO_FPGA}


class FrameError(ValueError):
    pass


def decode(data: bytes, types: dict[int, type[Frame]] = ALL_TYPES) -> Frame:
    """Decode exactly one 6-byte frame. Raises FrameError if it is invalid."""
    if len(data) != FRAME_LEN:
        raise FrameError(f"frame must be {FRAME_LEN} bytes, got {len(data)}")
    if data[0] != SYNC:
        raise FrameError("missing 0xA5 sync byte")
    t, b1, b2, b3, chk = data[1], data[2], data[3], data[4], data[5]
    if checksum(t, b1, b2, b3) != chk:
        raise FrameError(f"bad checksum for type 0x{t:02X}")
    cls = types.get(t)
    if cls is None:
        raise FrameError(f"unknown frame type 0x{t:02X}")
    return cls.from_payload(b1, b2, b3)


class FrameParser:
    """Streaming parser. Feed it any chunk of bytes, get complete frames back.

    A bad checksum or unknown TYPE drops the candidate frame: the parser
    discards its 0xA5 and searches for the next 0xA5, so a real frame that
    starts inside the bad bytes is still found. Bytes before a 0xA5 are junk
    and are discarded too. ``bad_frames`` counts dropped candidates and
    ``junk_bytes`` counts skipped bytes.
    """

    def __init__(self, types: dict[int, type[Frame]] = ALL_TYPES):
        self.types = types
        self.buf = bytearray()
        self.bad_frames = 0
        self.junk_bytes = 0
        self.frames_ok = 0
        self.last_error: str | None = None

    def feed(self, data: bytes) -> list[Frame]:
        self.buf.extend(data)
        out: list[Frame] = []
        while True:
            # Skip to the next sync byte.
            i = self.buf.find(SYNC)
            if i < 0:
                self.junk_bytes += len(self.buf)
                self.buf.clear()
                break
            if i > 0:
                self.junk_bytes += i
                del self.buf[:i]
            if len(self.buf) < FRAME_LEN:
                break
            candidate = bytes(self.buf[:FRAME_LEN])
            try:
                frame = decode(candidate, self.types)
            except FrameError as exc:
                self.bad_frames += 1
                self.last_error = str(exc)
                del self.buf[:1]  # resync on the next 0xA5
                continue
            del self.buf[:FRAME_LEN]
            self.frames_ok += 1
            out.append(frame)
        return out


def describe(frame: Frame) -> str:
    """Short human-readable form for logs."""
    raw = frame.to_bytes().hex(" ").upper()
    fields = {k: v for k, v in frame.__dict__.items()}
    return f"{frame.NAME} {fields} [{raw}]"
