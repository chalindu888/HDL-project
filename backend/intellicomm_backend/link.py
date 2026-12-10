"""Common interface for the FPGA link, and the in-memory simulation link.

The controller only sees a ``Link``:

* ``send(frame)``          - queue a PC->FPGA frame
* ``on_frame(frame)``      - callback: an FPGA->PC frame arrived
* ``on_connection(bool)``  - callback: link opened / lost
* ``on_bad_frames(n, msg)``- callback: the parser dropped ``n`` bad frames
* ``connected``, ``port``, ``mode``

All callbacks run on the asyncio thread (the serial link marshals them).
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Callable, Optional

from . import protocol as P
from .mock_fpga import MockFpga

log = logging.getLogger(__name__)


class Link:
    mode = "none"

    def __init__(self) -> None:
        self.on_frame: Callable[[P.Frame], None] = lambda f: None
        self.on_connection: Callable[[bool], None] = lambda c: None
        self.on_bad_frames: Callable[[int, str], None] = lambda n, m: None
        self.connected = False
        self.port: Optional[str] = None
        self.frames_tx = 0
        self.frames_rx = 0

    def send(self, frame: P.Frame) -> None:
        raise NotImplementedError

    def poke(self) -> None:
        """Deliver anything pending (simulation). No-op for real links."""

    async def run(self) -> None:
        """Background task (reader / clock). Runs until cancelled."""
        await asyncio.Event().wait()

    def close(self) -> None:
        pass


class SimLink(Link):
    """In-memory link to a ``MockFpga``; bytes go through the real parser.

    ``send()`` only feeds the mock. FPGA frames produced by the mock are
    delivered to ``on_frame`` by ``pump()``, never from inside ``send()``, so
    the controller is never re-entered while it is in the middle of an action.
    """

    mode = "simulation"

    def __init__(self, mock: Optional[MockFpga] = None) -> None:
        super().__init__()
        self.mock = mock or MockFpga()
        self.parser = P.FrameParser(P.FPGA_TO_PC)
        self.connected = True
        self.port = None
        self._pumping = False

    def send(self, frame: P.Frame) -> None:
        self.frames_tx += 1
        self.mock.feed(frame.to_bytes())

    def pump(self) -> int:
        """Deliver mock output to the controller until nothing is pending."""
        if self._pumping:
            return 0
        self._pumping = True
        delivered = 0
        try:
            while True:
                data = self.mock.take_output()
                if not data:
                    break
                bad_before = self.parser.bad_frames
                for frame in self.parser.feed(data):
                    self.frames_rx += 1
                    delivered += 1
                    try:
                        self.on_frame(frame)
                    except Exception:  # never let one frame kill the link
                        log.exception("error handling frame %s", frame)
                if self.parser.bad_frames != bad_before:
                    self.on_bad_frames(self.parser.bad_frames - bad_before,
                                       self.parser.last_error or "bad frame")
        finally:
            self._pumping = False
        return delivered

    poke = pump

    # Test / UI helpers -------------------------------------------------
    def advance(self, ms: int) -> None:
        self.mock.advance(ms)
        self.pump()

    async def run(self) -> None:
        """Real-time clock: advance the mock every 10 ms and deliver frames."""
        t0 = time.monotonic()
        base = self.mock.now_ms
        try:
            while True:
                await asyncio.sleep(0.01)
                self.mock.advance_to(base + int((time.monotonic() - t0) * 1000))
                self.pump()
        except asyncio.CancelledError:
            pass
