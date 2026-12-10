"""SerialLink with a fake serial port (no hardware)."""

import asyncio
import threading

from intellicomm_backend import protocol as P
from intellicomm_backend.serial_link import SerialLink


class FakeSerial:
    def __init__(self, chunks, fail_after=False):
        self.chunks = list(chunks)
        self.written = bytearray()
        self.fail_after = fail_after
        self.closed = False

    def read(self, n):
        if self.chunks:
            return self.chunks.pop(0)
        if self.fail_after:
            raise OSError("device unplugged")
        threading.Event().wait(0.01)
        return b""

    def write(self, data):
        self.written += data

    def close(self):
        self.closed = True


async def _run():
    hb = P.Heartbeat(2, 1, 15).to_bytes()
    sel = P.Select(3, 1, 0).to_bytes()
    opened = []

    def factory(port):
        if len(opened) == 0:
            s = FakeSerial([hb[:3], hb[3:] + b"\x00\xA5\x01" + sel], fail_after=True)
        else:
            s = FakeSerial([hb])
        opened.append(s)
        return s

    link = SerialLink("COM_TEST", serial_factory=factory, reconnect_s=0.05)
    frames, conn, bad = [], [], []
    link.on_frame = frames.append
    link.on_connection = conn.append
    link.on_bad_frames = lambda n, m: bad.append(n)
    task = asyncio.create_task(link.run())
    for _ in range(200):
        await asyncio.sleep(0.01)
        if len(opened) >= 2 and conn[-1:] == [True] and len(frames) >= 3:
            break
    link.send(P.Ping(9))
    task.cancel()
    await asyncio.sleep(0.05)
    return frames, conn, bad, opened


def test_serial_link_reads_resyncs_and_reconnects():
    frames, conn, bad, opened = asyncio.run(_run())
    assert frames[0] == P.Heartbeat(2, 1, 15)
    assert P.Select(3, 1, 0) in frames
    assert conn[:3] == [True, False, True]  # opened, lost, reopened
    assert sum(bad) >= 1
    assert opened[1].written == P.Ping(9).to_bytes()
