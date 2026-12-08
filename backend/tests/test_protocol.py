import pytest

from intellicomm_backend import protocol as P


def h(s: str) -> bytes:
    return bytes.fromhex(s)


# Worked example, protocol-uart.md §6 (byte-exact)
WORKED = [
    (P.SetGroup(0, 0, 4), "A5 82 00 00 04 86"),
    (P.SetGroup(1, 4, 6), "A5 82 01 04 06 81"),
    (P.SetGroup(2, 10, 6), "A5 82 02 0A 06 8C"),
    (P.SetGroup(3, 16, 4), "A5 82 03 10 04 95"),
    (P.SetPage(7, 20, 4), "A5 83 07 14 04 94"),
    (P.Ack(0x83, 0, 7), "A5 07 83 00 07 83"),
    (P.Cursor(7, 0, 0), "A5 02 07 00 00 05"),
    (P.Cursor(7, 1, 4), "A5 02 07 01 04 00"),
    (P.Select(7, 4, 0), "A5 03 07 04 00 00"),
]


@pytest.mark.parametrize("frame,hexstr", WORKED)
def test_worked_example_encode(frame, hexstr):
    assert frame.to_bytes() == h(hexstr)


@pytest.mark.parametrize("frame,hexstr", WORKED)
def test_worked_example_decode(frame, hexstr):
    assert P.decode(h(hexstr)) == frame


def test_v3_set_scan_example_byte_exact():
    # protocol-uart.md §5: SET_SCAN with 30 s and 3 loops
    assert P.SetScan(300, 3).to_bytes() == h("A5 84 01 2C 03 AA")
    assert P.decode(h("A5 84 01 2C 03 AA")) == P.SetScan(300, 3)


def test_v3_set_dwell_and_off_period():
    assert P.SetDwell(450).to_bytes() == h("A5 8A 01 C2 00 49")
    assert P.SetScan(0, 3).to_bytes() == h("A5 84 00 00 03 87")
    assert P.PROTOCOL_VERSION == 3


def test_checksum():
    assert P.checksum(0x82, 0x00, 0x00, 0x04) == 0x86
    assert P.checksum(0x07, 0x83, 0x00, 0x07) == 0x83


ALL = [P.Heartbeat(2, 0x1F, 15), P.Cursor(1, 1, 200), P.Select(9, 3, 1), P.Back(4, 1),
       P.Emergency(1, 2), P.Switch(P.SW_LONG, 0x1234), P.Ack(0x84, 1, 99),
       P.LegacySpeak(23, 1), P.PredictResult(1, 2, 0xFF), P.Idle(5), P.LegacyState(2, 3, 18),
       P.Ping(77), P.SetGroup(15, 250, 5), P.SetPage(255, 255, 16), P.SetScan(300, 9), P.SetScan(0, 1), P.SetDwell(450),
       P.SetPress(50, 30, 100), P.Pause(1), P.EmergencyClear(), P.PredictQuery(63),
       P.SetMode(0)]


@pytest.mark.parametrize("frame", ALL, ids=lambda f: f.NAME)
def test_roundtrip_every_type(frame):
    data = frame.to_bytes()
    assert len(data) == 6 and data[0] == 0xA5 and data[1] == frame.TYPE
    assert P.decode(data) == frame


def test_switch_held_is_16_bit_big_endian():
    assert P.Switch(P.SW_SHORT, 300).to_bytes()[2:5] == bytes([2, 0x01, 0x2C])


def test_heartbeat_flags():
    hb = P.Heartbeat(2, 0b10101, 15)
    assert hb.host_mode and not hb.paused and hb.emergency_latched and not hb.wait_page
    assert hb.switch_down


def test_encode_rejects_out_of_range():
    with pytest.raises(ValueError):
        P.SetGroup(0, 0, 256).to_bytes()


def test_decode_errors():
    with pytest.raises(P.FrameError):
        P.decode(h("A5 82 00 00 04 87"))  # bad checksum
    with pytest.raises(P.FrameError):
        P.decode(h("A5 7F 00 00 00 7F"))  # unknown type
    with pytest.raises(P.FrameError):
        P.decode(h("A4 82 00 00 04 86"))  # no sync
    with pytest.raises(P.FrameError):
        P.decode(h("A5 82 00"))


def test_parser_split_chunks():
    stream = b"".join(f.to_bytes() for f, _ in WORKED)
    p = P.FrameParser()
    out = []
    for i in range(len(stream)):
        out += p.feed(stream[i:i + 1])
    assert out == [f for f, _ in WORKED]
    assert p.bad_frames == 0


def test_parser_resync_after_junk_and_bad_frames():
    good1 = P.Cursor(7, 0, 1).to_bytes()
    good2 = P.Select(7, 4, 0).to_bytes()
    bad_chk = h("A5 02 07 00 00 06")
    unknown = h("A5 55 00 00 00 55")
    # A bad frame whose bytes contain the start of a real frame
    tricky = h("A5 03") + good2  # truncated candidate followed by a real frame
    stream = h("00 13 FF") + good1 + bad_chk + unknown + tricky + good1
    p = P.FrameParser(P.FPGA_TO_PC)
    out = p.feed(stream)
    assert out == [P.Cursor(7, 0, 1), P.Select(7, 4, 0), P.Cursor(7, 0, 1)]
    assert p.bad_frames >= 3
    assert p.junk_bytes > 0


def test_parser_direction_filter():
    # A PC->FPGA frame is "unknown" to the FPGA->PC parser.
    p = P.FrameParser(P.FPGA_TO_PC)
    assert p.feed(P.Ping(1).to_bytes()) == []
    assert p.bad_frames == 1
    p2 = P.FrameParser(P.PC_TO_FPGA)
    assert p2.feed(P.Ping(1).to_bytes()) == [P.Ping(1)]


def test_parser_sync_byte_inside_payload():
    # 0xA5 as a payload byte must not confuse the parser when the frame is valid.
    f = P.Cursor(0xA5, 1, 0xA5)
    p = P.FrameParser()
    assert p.feed(f.to_bytes() + f.to_bytes()) == [f, f]
