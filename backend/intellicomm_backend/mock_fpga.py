"""Software copy of the FPGA scan engine (protocol-uart.md v3: §3, §3.1, §3.2).

It mirrors rtl/scan_engine.v, rtl/switch_input.v and rtl/cmd_decoder.v:
* press length = number of 10 ms ticks held; thresholds compare with >=
  (long_reached fires when the hold reaches exactly the long threshold)
* SWITCH frames are sent for every press in every state (informational)
* a pass = "level length" scan steps since the last reset (page, level
  change, or a non-ignored switch-down)
* EMERGENCY needs host mode, but works in WAIT_PAGE and PAUSE
* losing host mode drops the page and clears PAUSE
* v3: scan period 0 = no auto-advance (and no max_loops / IDLE); board
  buttons BTNU/BTND/BTNC/BTNL/BTNR are the main input (§3.2); SWITCH frames
  and the heartbeat switch flag reflect the external switch (JA1) only

The mock talks real 6-byte frames: feed it PC->FPGA bytes with ``feed()``
and collect FPGA->PC bytes with ``take_output()``. Time is fully injected:
nothing happens until ``advance(ms)`` / ``advance_to(ms)`` is called, so
tests are deterministic. Internally time runs in 10 ms ticks, like the FPGA.

Switch input: ``switch_down()`` and ``switch_up()``; both act at the current
mock time. The press length is the number of 10 ms ticks the switch was
held.

What this mock does NOT emulate: the standalone ``comm_fsm`` menu. When host
mode is lost (no PC frame for 5 s, or ``SET_MODE(0)``) it simply stops
scanning. ``legacy_speak()`` can inject a ``LEGACY_SPEAK`` frame for tests.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, Optional, Union

from . import protocol as P
from .paths import REPO_ROOT

log = logging.getLogger(__name__)

TICK_MS = 10
HEARTBEAT_MS = 1000
WAIT_PAGE_TIMEOUT_MS = 3000
HOST_TIMEOUT_MS = 5000
PRED_TABLE_FILE = REPO_ROOT / "rtl" / "mem" / "pred_top3.mem"


def load_pred_table(path: Path = PRED_TABLE_FILE) -> Optional[list[tuple[int, int, int]]]:
    """Read the 64-line AABBCC table the FPGA loads with $readmemh."""
    try:
        lines = [ln.strip() for ln in Path(path).read_text().splitlines()]
    except OSError:
        return None
    rows = []
    for ln in lines:
        ln = ln.split("//")[0].strip()
        if not ln:
            continue
        v = int(ln, 16)
        rows.append(((v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF))
    return rows[:64] if len(rows) >= 64 else None


class MockFpga:
    def __init__(self, on_tx: Optional[Callable[[bytes], None]] = None,
                 predictor: Union[str, None, list] = "auto"):
        """``predictor``: "auto" loads rtl/mem/pred_top3.mem (PREDICTOR_EN=1);
        None models PREDICTOR_EN=0 (PREDICT_QUERY -> ACK status 2)."""
        self.on_tx = on_tx
        self.pred_table = load_pred_table() if predictor == "auto" else predictor
        self.outbox: list[bytes] = []
        self.parser = P.FrameParser(P.PC_TO_FPGA)
        self.now_ms = 0

        # Settings (defaults from protocol §5)
        self.scan_period = 300  # 100 ms units; 0 = auto-advance off (v3 default 30 s)
        self.dwell = 300  # 100 ms units (v3 default 30 s)
        self.max_loops = 3
        self.accept = 10  # 10 ms
        self.long = 10  # 100 ms
        self.very_long = 30  # 100 ms

        # Page
        self.has_page = False
        self.token = 0
        self.n_items = 0
        self.n_groups = 0
        self.groups: list[tuple[int, int]] = []  # (start, length)
        self.staged: dict[int, tuple[int, int]] = {}

        # Scan state
        self.level = P.LEVEL_ITEM
        self.cursor = 0
        self.group = 0  # current group while at ITEM level of a grouped page
        self.step_ms = 0
        self.steps = 0  # scan steps in the current pass
        self.loops = 0  # completed passes with no press
        self.idle_sent = False
        self.waiting = False
        self.wait_ms = 0
        self.paused = False
        self.emergency = False
        self.host_mode = False
        self.last_pc_ms = 0
        self.hb_ms = 0

        # Switch state
        self.sw_down = False  # physical switch
        self.sw_ignored = False  # press started in WAIT/PAUSE/no page: no action
        self.sw_held = 0  # ticks
        self.sw_very_long = False

        self.frames_sent: list[P.Frame] = []  # for tests / debugging

    # ------------------------------------------------------------------ I/O
    def _send(self, frame: P.Frame) -> None:
        data = frame.to_bytes()
        self.frames_sent.append(frame)
        if self.on_tx is not None:
            self.on_tx(data)
        else:
            self.outbox.append(data)

    def take_output(self) -> bytes:
        data = b"".join(self.outbox)
        self.outbox.clear()
        return data

    def feed(self, data: bytes) -> None:
        """Receive PC->FPGA bytes."""
        for frame in self.parser.feed(data):
            self._handle_command(frame)

    # ------------------------------------------------------------- helpers
    @property
    def grouped(self) -> bool:
        return self.n_groups >= 2

    def _top_level(self) -> int:
        return P.LEVEL_GROUP if self.grouped else P.LEVEL_ITEM

    def _bounds(self) -> tuple[int, int]:
        """First and last cursor value of the current level."""
        if self.level == P.LEVEL_GROUP:
            return 0, self.n_groups - 1
        if self.grouped:
            start, length = self.groups[self.group]
            return start, start + length - 1
        return 0, self.n_items - 1

    def _step_time_ms(self) -> int:
        first, _ = self._bounds()
        units = self.dwell if self.cursor == first else self.scan_period
        return units * 100

    def _send_cursor(self) -> None:
        self._send(P.Cursor(self.token, self.level, self.cursor))

    def _restart_level(self) -> None:
        self.level = self._top_level()
        self.cursor = 0
        self.group = 0
        self.step_ms = 0
        self.steps = 0
        self.loops = 0
        self._send_cursor()

    def _leave_host_mode(self) -> None:
        """cmd_decoder clears PAUSE; scan_engine drops the page."""
        self.host_mode = False
        self.paused = False
        self.has_page = False
        self.waiting = False
        self.wait_ms = 0
        self.step_ms = 0

    def _enter_wait(self) -> None:
        self.waiting = True
        self.wait_ms = 0

    def _flags(self) -> int:
        f = 0
        if self.host_mode:
            f |= P.Heartbeat.FLAG_HOST_MODE
        if self.paused:
            f |= P.Heartbeat.FLAG_PAUSED
        if self.emergency:
            f |= P.Heartbeat.FLAG_EMERGENCY
        if self.waiting:
            f |= P.Heartbeat.FLAG_WAIT_PAGE
        if self.sw_down:
            f |= P.Heartbeat.FLAG_SWITCH_DOWN
        return f

    @property
    def scanning(self) -> bool:
        return (self.has_page and self.host_mode and not self.waiting
                and not self.paused and not self.sw_down and self.scan_period > 0)

    # ------------------------------------------------------------ commands
    def _ack(self, cmd: int, status: int, echo: int) -> None:
        self._send(P.Ack(cmd, status, echo))

    def _handle_command(self, f: P.Frame) -> None:
        self.last_pc_ms = self.now_ms
        t = f.TYPE
        if isinstance(f, P.Ping):
            self._ack(t, P.ACK_OK, f.nonce)
        elif isinstance(f, P.SetGroup):
            if 0 <= f.group <= 15 and 1 <= f.length <= 255:
                self.staged[f.group] = (f.start, f.length)
                self._ack(t, P.ACK_OK, f.group)
            else:
                self._ack(t, P.ACK_BAD_VALUE, f.group)
        elif isinstance(f, P.SetPage):
            self._set_page(f)
        elif isinstance(f, P.SetScan):
            echo = (f.scan_period >> 8) & 0xFF  # ACK echoes command B1 (high byte)
            if (f.scan_period == 0 or 5 <= f.scan_period <= 300) and 1 <= f.max_loops <= 9:
                self.scan_period, self.max_loops = f.scan_period, f.max_loops
                self._ack(t, P.ACK_OK, echo)
            else:
                self._ack(t, P.ACK_BAD_VALUE, echo)
        elif isinstance(f, P.SetDwell):
            echo = (f.dwell >> 8) & 0xFF
            if 5 <= f.dwell <= 450:
                self.dwell = f.dwell
                self._ack(t, P.ACK_OK, echo)
            else:
                self._ack(t, P.ACK_BAD_VALUE, echo)
        elif isinstance(f, P.SetPress):
            if (1 <= f.accept <= 50 and 3 <= f.long <= 30
                    and f.long + 5 <= f.very_long <= 100):
                self.accept, self.long, self.very_long = f.accept, f.long, f.very_long
                self._ack(t, P.ACK_OK, f.accept)
            else:
                self._ack(t, P.ACK_BAD_VALUE, f.accept)
        elif isinstance(f, P.Pause):
            if f.on in (0, 1):
                self.paused = bool(f.on)
                self._ack(t, P.ACK_OK, f.on)
            else:
                self._ack(t, P.ACK_BAD_VALUE, f.on)
        elif isinstance(f, P.EmergencyClear):
            self.emergency = False
            self._send(P.Emergency(0, 2))
            self._ack(t, P.ACK_OK, 0)
        elif isinstance(f, P.PredictQuery):
            if self.pred_table is None:
                self._ack(t, P.ACK_BAD_STATE, f.previous)  # predictor absent (§3.1.7)
            elif 0 <= f.previous <= 63:
                self._ack(t, P.ACK_OK, f.previous)
                self._send(P.PredictResult(*self.pred_table[f.previous]))
            else:
                self._ack(t, P.ACK_BAD_VALUE, f.previous)
        elif isinstance(f, P.SetMode):
            if f.host in (0, 1):
                if f.host:
                    self.host_mode = True
                elif self.host_mode:
                    self._leave_host_mode()
                self._ack(t, P.ACK_OK, f.host)
            else:
                self._ack(t, P.ACK_BAD_VALUE, f.host)

    def _set_page(self, f: P.SetPage) -> None:
        staged = self.staged
        ok = 1 <= f.count <= 255 and 0 <= f.groups <= 16
        groups: list[tuple[int, int]] = []
        if ok:
            for g in range(f.groups):
                if g not in staged:
                    ok = False
                    break
                start, length = staged[g]
                if start + length > f.count:
                    ok = False
                    break
                groups.append((start, length))
        if not ok:
            # Old page kept; staging is left as it was (undefined per §3.1.4).
            self._ack(P.SetPage.TYPE, P.ACK_BAD_VALUE, f.token)
            return
        self.staged = {}  # cleared by every successful SET_PAGE
        self.has_page = True
        self.host_mode = True
        self.token = f.token
        self.n_items = f.count
        self.n_groups = f.groups
        self.groups = groups
        self.waiting = False
        self.idle_sent = False
        self.level = self._top_level()
        self.cursor = 0
        self.group = 0
        self.step_ms = 0
        self.steps = 0
        self.loops = 0
        if self.sw_down:
            self.sw_ignored = True  # a press in progress belonged to the old page (§3.1.9)
        self._ack(P.SetPage.TYPE, P.ACK_OK, f.token)
        self._send_cursor()

    # -------------------------------------------------------------- switch
    def switch_down(self) -> None:
        if self.sw_down:
            return
        self.sw_down = True
        self.sw_held = 0
        self.sw_very_long = False
        # A press that starts while it cannot act is ignored until release
        # (it still produces SWITCH frames, and a very long press still
        # raises EMERGENCY).
        self.sw_ignored = (self.waiting or self.paused or not self.has_page
                           or not self.host_mode)
        if not self.sw_ignored:
            # Any non-ignored press, even one that ends up rejected, shows the
            # user is present: restart the max_loops count, re-arm IDLE (§3.1.5).
            self.steps = 0
            self.loops = 0
            self.idle_sent = False
        self._send(P.Switch(P.SW_DOWN, 0))

    def _press_ok(self) -> bool:
        return (not self.waiting and self.has_page and self.host_mode
                and not self.sw_ignored and not self.paused)

    def switch_up(self) -> None:
        if not self.sw_down:
            return
        self.sw_down = False
        if self.sw_very_long:
            return  # the rest of a very long press (and its release) is ignored
        held = self.sw_held
        if held < self.accept:
            self._send(P.Switch(P.SW_REJECTED, held))
        elif held < self.long * 10:
            if self._press_ok():
                self._short_press()
            self._send(P.Switch(P.SW_SHORT, held))
        else:
            if self._press_ok():
                self._long_press()
            self._send(P.Switch(P.SW_LONG, held))

    def _short_press(self, source: int = 0) -> None:
        if self.level == P.LEVEL_GROUP:
            start, length = self.groups[self.cursor]
            if length == 1:
                self._send(P.Select(self.token, start, source))
                self._enter_wait()
            else:
                self.level = P.LEVEL_ITEM
                self.group = self.cursor
                self.cursor = start
                self.step_ms = 0
                self.steps = 0
                self.loops = 0
                self._send_cursor()
        else:
            self._send(P.Select(self.token, self.cursor, source))
            self._enter_wait()

    def _long_press(self, source: int = 0) -> None:
        if self.level == P.LEVEL_ITEM and self.grouped:
            self.level = P.LEVEL_GROUP
            self.cursor = self.group
            self.step_ms = 0
            self.steps = 0
            self.loops = 0
            self._send_cursor()
        else:
            self._send(P.Back(self.token, source))
            self._enter_wait()

    def _raise_emergency(self, source: int) -> None:
        if not self.host_mode:
            return  # scan engine disabled outside host mode
        self.emergency = True
        self._send(P.Emergency(1, source))
        self._enter_wait()

    # Board buttons (host mode, protocol §3.2) ------------------------------
    # Each acts once, on the press edge. BTNU/BTND/BTNC/BTNL are ignored in
    # WAIT_PAGE, while paused, with no page or outside host mode. BTNR always
    # works (in host mode).
    def _button_ok(self) -> bool:
        return self.has_page and self.host_mode and not self.waiting and not self.paused

    def _button_activity(self) -> None:
        """Any accepted button press resets max_loops and re-arms IDLE."""
        self.steps = 0
        self.loops = 0
        self.idle_sent = False

    def _move(self, delta: int) -> None:
        if not self._button_ok():
            return
        self._button_activity()
        first, last = self._bounds()
        length = last - first + 1
        self.cursor = first + (self.cursor - first + delta) % length
        self.step_ms = 0  # restart the step timer: a full period before auto-advance
        self._send_cursor()

    def button_down(self) -> None:
        """BTND: next (cursor + 1, wraps)."""
        self._move(+1)

    def button_up(self) -> None:
        """BTNU: previous (cursor - 1, wraps)."""
        self._move(-1)

    def button_select(self) -> None:
        """BTNC: same as a switch short press, source 1."""
        if self._button_ok():
            self._button_activity()
            self._short_press(source=1)

    def button_back(self) -> None:
        """BTNL: same as a switch long press, source 1."""
        if self._button_ok():
            self._button_activity()
            self._long_press(source=1)

    def button_emergency(self) -> None:
        """BTNR: EMERGENCY(1, source 1). Works in WAIT_PAGE and PAUSE."""
        self._raise_emergency(1)

    def press_button(self, name: str) -> None:
        """Press a board button by contract name: up/down/select/back/emergency."""
        actions = {"up": self.button_up, "down": self.button_down,
                   "select": self.button_select, "back": self.button_back,
                   "emergency": self.button_emergency}
        if name not in actions:
            raise ValueError(f"unknown button: {name!r}")
        actions[name]()

    def legacy_speak(self, msg_id: int, source: int = 0) -> None:
        """Test helper: emit LEGACY_SPEAK as the standalone path would."""
        self._send(P.LegacySpeak(msg_id, source))

    # ---------------------------------------------------------------- time
    def advance(self, ms: int) -> None:
        self.advance_to(self.now_ms + ms)

    def advance_to(self, target_ms: int) -> None:
        while self.now_ms + TICK_MS <= target_ms:
            self._tick()

    def _tick(self) -> None:
        self.now_ms += TICK_MS

        # Host-mode watchdog (cmd_decoder): 5 s without a valid PC frame.
        if self.host_mode and self.now_ms - self.last_pc_ms >= HOST_TIMEOUT_MS:
            log.info("mock fpga: no PC frame for 5 s, falling back to standalone")
            self._leave_host_mode()

        # Switch classification while held (switch_input)
        if self.sw_down:
            self.sw_held = min(self.sw_held + 1, 0xFFFF)
            if not self.sw_very_long:
                if self.sw_held >= self.very_long * 10:
                    self.sw_very_long = True
                    self._raise_emergency(0)  # works in WAIT_PAGE and PAUSE too
                    self._send(P.Switch(P.SW_VERY_LONG, self.sw_held))
                elif self.sw_held == self.long * 10:
                    self._send(P.Switch(P.SW_LONG_REACHED, self.sw_held))

        if self.host_mode and self.waiting:
            # WAIT_PAGE fallback: re-commit the old page from the top level.
            self.wait_ms += TICK_MS
            if self.wait_ms >= WAIT_PAGE_TIMEOUT_MS:
                self.waiting = False
                self.wait_ms = 0
                if self.has_page:
                    self._restart_level()  # IDLE is NOT re-armed (as in the RTL)
        elif self.scanning:
            # The step timer freezes (is not restarted) while held or paused.
            self.step_ms += TICK_MS
            if self.step_ms >= self._step_time_ms():
                self._step()

        # Heartbeat
        self.hb_ms += TICK_MS
        if self.hb_ms >= HEARTBEAT_MS:
            self.hb_ms = 0
            self._send(P.Heartbeat(P.PROTOCOL_VERSION, self._flags(), min(self.scan_period, 255)))

    def _step(self) -> None:
        self.step_ms = 0
        first, last = self._bounds()
        length = last - first + 1
        pass_done = self.steps + 1 >= length
        if pass_done and self.loops + 1 >= self.max_loops \
                and self.level == P.LEVEL_ITEM and self.grouped:
            # max_loops at ITEM level: back to GROUP level on the current group.
            self.steps = 0
            self.loops = 0
            self.level = P.LEVEL_GROUP
            self.cursor = self.group
            self._send_cursor()
            return
        send_idle = False
        if pass_done:
            self.steps = 0
            if self.loops + 1 >= self.max_loops:
                self.loops = 0
                if not self.idle_sent:
                    self.idle_sent = True
                    send_idle = True
            else:
                self.loops += 1
        else:
            self.steps += 1
        self.cursor = first if self.cursor >= last else self.cursor + 1
        self._send_cursor()
        if send_idle:
            self._send(P.Idle(self.token))
