"""Hardware link: pyserial on a reader thread, auto-reconnect every 2 s.

Frames read on the thread are handed to the asyncio loop with
``call_soon_threadsafe``; writes come from the asyncio thread under a lock.

NOTE: this path has been exercised only with a fake serial object in the
tests; it has not been run against a real Nexys A7 board.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Any, Callable, Optional

from . import protocol as P
from .link import Link

log = logging.getLogger(__name__)

BAUD = 115200
RECONNECT_S = 2.0


def list_ports() -> list[dict]:
    try:
        from serial.tools import list_ports as lp
    except ImportError:  # pragma: no cover
        return []
    return [{"device": p.device, "description": p.description, "hwid": p.hwid}
            for p in lp.comports()]


def _default_factory(port: str):
    import serial  # pyserial

    return serial.Serial(port, BAUD, bytesize=8, parity="N", stopbits=1,
                         timeout=0.05, write_timeout=0.5)


class SerialLink(Link):
    mode = "hardware"

    def __init__(self, port: str, serial_factory: Callable[[str], Any] = _default_factory,
                 reconnect_s: float = RECONNECT_S) -> None:
        super().__init__()
        self.port = port
        self.factory = serial_factory
        self.reconnect_s = reconnect_s
        self.parser = P.FrameParser(P.FPGA_TO_PC)
        self._ser = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    # --------------------------------------------------------------- send
    def send(self, frame: P.Frame) -> None:
        with self._lock:
            ser = self._ser
            if ser is None:
                return
            try:
                ser.write(frame.to_bytes())
                self.frames_tx += 1
            except Exception as exc:  # serial lost while writing
                log.warning("serial write failed: %s", exc)
                self._drop_locked()

    # ------------------------------------------------------------ thread
    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._thread = threading.Thread(target=self._reader, name="serial-reader", daemon=True)
        self._thread.start()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            pass
        finally:
            self.close()

    def _post(self, fn, *args) -> None:
        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(fn, *args)

    def _drop_locked(self) -> None:
        ser, self._ser = self._ser, None
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass
            if self.connected:
                self.connected = False
                self._post(self.on_connection, False)

    def _reader(self) -> None:
        while not self._stop.is_set():
            if self._ser is None:
                try:
                    ser = self.factory(self.port)
                except Exception as exc:
                    log.info("cannot open %s (%s); retrying in %.0f s", self.port, exc,
                             self.reconnect_s)
                    self._stop.wait(self.reconnect_s)
                    continue
                with self._lock:
                    self._ser = ser
                    self.parser = P.FrameParser(P.FPGA_TO_PC)
                    self.connected = True
                log.info("serial port %s open", self.port)
                self._post(self.on_connection, True)
            try:
                data = self._ser.read(64) if self._ser is not None else b""
            except Exception as exc:
                log.warning("serial read failed: %s", exc)
                with self._lock:
                    self._drop_locked()
                self._stop.wait(self.reconnect_s)
                continue
            if not data:
                continue
            bad_before = self.parser.bad_frames
            for frame in self.parser.feed(data):
                self.frames_rx += 1
                self._post(self.on_frame, frame)
            if self.parser.bad_frames != bad_before:
                self._post(self.on_bad_frames, self.parser.bad_frames - bad_before,
                           self.parser.last_error or "bad frame")

    def close(self) -> None:
        self._stop.set()
        with self._lock:
            self._drop_locked()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.0)


def wait_for(cond, timeout=2.0, interval=0.01) -> bool:  # small helper for tests
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(interval)
    return cond()
