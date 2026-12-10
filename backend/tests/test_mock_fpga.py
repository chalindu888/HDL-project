"""Mock scan engine semantics (protocol-uart.md Â§3)."""

from intellicomm_backend import protocol as P
from intellicomm_backend.mock_fpga import MockFpga


class M:
    """Drives a MockFpga with raw bytes and records decoded output frames."""

    def __init__(self, period=15, dwell=22, loops=3):
        """Timing is set explicitly (v3 reset defaults are 30 s / 30 s)."""
        self.fpga = MockFpga()
        self.parser = P.FrameParser(P.FPGA_TO_PC)
        self.out: list[P.Frame] = []
        self.t = 0
        if period is not None:
            self.timing(period, dwell, loops)
            self.out = []

    def timing(self, period, dwell, loops):
        self.send(P.SetScan(period, loops), P.SetDwell(dwell))

    def send(self, *frames):
        for f in frames:
            self.fpga.feed(f.to_bytes())
        self._collect()

    def _collect(self):
        self.out += self.parser.feed(self.fpga.take_output())

    def advance(self, ms):
        # Keep host mode alive like the backend does (PING every second).
        for _ in range(ms // 10):
            self.fpga.advance(10)
            self.t += 10
            if self.t % 1000 == 0:
                self.fpga.feed(P.Ping(0).to_bytes())
            self._collect()

    def press(self, ms):
        self.fpga.switch_down()
        self.advance(ms)
        self.fpga.switch_up()
        self._collect()

    def take(self, cls=None, drop=(P.Heartbeat, P.Ack, P.Switch)):
        out, self.out = self.out, []
        if cls is not None:
            return [f for f in out if isinstance(f, cls)]
        return [f for f in out if not isinstance(f, drop)]

    def page(self, token, n, groups=()):
        frames = [P.SetGroup(i, s, l) for i, (s, l) in enumerate(groups)]
        self.send(*frames, P.SetPage(token, n, len(groups)))


WORKED_GROUPS = [(0, 4), (4, 6), (10, 6), (16, 4)]


def cursors(frames):
    return [(f.level, f.index) for f in frames if isinstance(f, P.Cursor)]


def test_worked_example_byte_exact():
    m = M()
    m.page(7, 20, WORKED_GROUPS)
    raw = b"".join(f.to_bytes() for f in m.out if not isinstance(f, P.Heartbeat))
    assert bytes.fromhex("A5 07 83 00 07 83 A5 02 07 00 00 05") in raw
    m.take()
    m.advance(2200)  # dwell on group 0 -> group 1
    assert cursors(m.take()) == [(0, 1)]
    m.press(150)
    f = m.take()
    assert f == [P.Cursor(7, 1, 4)]
    assert f[0].to_bytes() == bytes.fromhex("A5 02 07 01 04 00")
    m.press(150)
    f = m.take()
    assert f == [P.Select(7, 4, 0)]
    assert f[0].to_bytes() == bytes.fromhex("A5 03 07 04 00 00")


def test_flat_page_dwell_scan_and_wrap():
    m = M()
    m.page(1, 3)
    assert m.take() == [P.Cursor(1, 1, 0)]
    m.advance(2190)
    assert m.take() == []  # still dwelling on item 0
    m.advance(10)
    assert m.take() == [P.Cursor(1, 1, 1)]  # dwell = 2.2 s
    m.advance(1500)
    assert m.take() == [P.Cursor(1, 1, 2)]  # scan period = 1.5 s
    m.advance(1500)
    assert m.take() == [P.Cursor(1, 1, 0)]  # wrap
    m.advance(2200)
    assert m.take() == [P.Cursor(1, 1, 1)]  # dwell again on item 0


def test_flat_short_press_selects():
    m = M()
    m.page(3, 5)
    m.advance(2200)
    m.take()
    m.press(150)
    out = m.out
    assert m.take() == [P.Select(3, 1, 0)]
    sw = [f for f in out if isinstance(f, P.Switch)]
    assert [s.event for s in sw] == [P.SW_DOWN, P.SW_SHORT]
    assert sw[-1].held == 15


def test_grouped_item_level_dwell_on_group_first_item_and_wrap_inside_group():
    m = M()
    m.page(2, 20, WORKED_GROUPS)
    m.take()
    m.advance(2200)
    m.take()
    m.press(150)  # enter group 1 (items 4..9)
    assert m.take() == [P.Cursor(2, 1, 4)]
    m.advance(2190)
    assert m.take() == []
    m.advance(10)
    assert m.take() == [P.Cursor(2, 1, 5)]
    m.advance(1500 * 5)
    assert cursors(m.take()) == [(1, 6), (1, 7), (1, 8), (1, 9), (1, 4)]


def test_one_item_group_selects_directly():
    m = M()
    m.page(4, 5, [(0, 1), (1, 4)])
    m.take()
    m.press(150)
    assert m.take() == [P.Select(4, 0, 0)]


def test_switch_held_pauses_scanning():
    m = M()
    m.page(1, 3)
    m.take()
    m.fpga.switch_down()
    m.advance(2800)  # longer than the dwell, but < very long
    assert cursors(m.take()) == []
    m.fpga.switch_up()
    m._collect()
    m.take()


def test_long_press_levels():
    m = M()
    m.page(5, 20, WORKED_GROUPS)
    m.advance(2200)
    m.take()
    m.press(150)
    assert m.take() == [P.Cursor(5, 1, 4)]
    m.press(1200)  # long at ITEM level of grouped page -> GROUP level on that group
    out = m.out
    assert m.take() == [P.Cursor(5, 0, 1)]
    assert [s.event for s in out if isinstance(s, P.Switch)] == \
        [P.SW_DOWN, P.SW_LONG_REACHED, P.SW_LONG]
    m.press(1200)  # long at GROUP level -> BACK
    assert m.take() == [P.Back(5, 0)]
    assert m.fpga.waiting


def test_long_press_flat_is_back():
    m = M()
    m.page(6, 4)
    m.take()
    m.press(1000)
    assert m.take() == [P.Back(6, 0)]


def test_very_long_fires_without_release_and_rest_ignored():
    m = M()
    m.page(8, 4)
    m.take()
    m.fpga.switch_down()
    m.advance(2990)
    assert m.take(P.Emergency) == []
    m.advance(10)
    out = m.out
    assert m.take() == [P.Emergency(1, 0)]
    assert P.SW_VERY_LONG in [s.event for s in out if isinstance(s, P.Switch)]
    assert m.fpga.emergency and m.fpga.waiting
    m.advance(500)
    m.fpga.switch_up()
    m._collect()
    assert m.take(P.Switch) == []  # nothing on release
    assert m.take() == []


def test_rejected_press():
    m = M()
    m.page(9, 4)
    m.take()
    m.press(50)  # < accept (100 ms)
    out = m.out
    assert m.take() == []
    assert [s.event for s in out if isinstance(s, P.Switch)][-1] == P.SW_REJECTED


def test_max_loops_item_level_returns_to_group_level():
    m = M()
    m.timing(5, 5, 2)  # 500 ms steps, 2 loops
    m.page(10, 20, WORKED_GROUPS)
    m.advance(500)
    m.take()
    m.press(150)
    assert m.take() == [P.Cursor(10, 1, 4)]
    m.advance(500 * 12)  # 2 full passes of 6 items
    c = cursors(m.take())
    assert c[-1] == (0, 1)
    assert (0, 1) not in c[:-1]


def test_max_loops_top_level_sends_idle_once():
    m = M()
    m.timing(5, 5, 1)
    m.page(11, 3)
    m.take()
    m.advance(500 * 3)
    out = m.take()
    assert out[-2:] == [P.Cursor(11, 1, 0), P.Idle(11)]
    m.advance(500 * 9)  # three more passes
    assert m.take(P.Idle) == []  # only once
    assert m.fpga.has_page  # keeps scanning
    m.page(12, 3)  # a new page re-arms IDLE
    m.take()
    m.advance(1500)
    assert m.take(P.Idle) == [P.Idle(12)]


def test_wait_page_and_new_page():
    m = M()
    m.page(13, 4)
    m.take()
    m.press(150)
    assert m.take() == [P.Select(13, 0, 0)]
    m.advance(2500)
    assert m.take() == []  # no scanning in WAIT_PAGE
    m.press(150)  # press that starts in WAIT_PAGE: SWITCH frames only (§3.1.1)
    assert [s.event for s in m.take(P.Switch)] == [P.SW_DOWN, P.SW_SHORT]
    assert m.take() == []
    m.page(14, 2)
    assert m.take() == [P.Cursor(14, 1, 0)]
    assert not m.fpga.waiting


def test_wait_page_timeout_resumes_old_page_from_level_start():
    m = M()
    m.page(15, 20, WORKED_GROUPS)
    m.advance(2200)
    m.take()
    m.press(150)
    m.advance(2200)
    m.press(150)
    assert m.take() == [P.Cursor(15, 1, 4), P.Cursor(15, 1, 5), P.Select(15, 5, 0)]
    m.advance(2990)
    assert m.take() == []
    m.advance(10)
    assert m.take() == [P.Cursor(15, 0, 0)]
    assert not m.fpga.waiting


def test_bad_set_page_keeps_old_page():
    m = M()
    m.page(16, 4)
    m.take(P.Ack)
    m.send(P.SetGroup(0, 0, 3), P.SetGroup(1, 3, 5), P.SetPage(17, 6, 2))  # 3+5 > 6
    acks = m.take(P.Ack)
    assert acks[-1] == P.Ack(0x83, P.ACK_BAD_VALUE, 17)
    assert m.fpga.token == 16
    m.send(P.SetPage(18, 6, 2))  # groups were not staged again
    assert m.take(P.Ack)[-1].status == P.ACK_BAD_VALUE


def test_settings_validation():
    m = M()
    m.send(P.SetScan(4, 3), P.SetScan(301, 3), P.SetScan(0, 3), P.SetScan(300, 3),
           P.SetScan(5, 0), P.SetScan(5, 10),
           P.SetDwell(4), P.SetDwell(451), P.SetDwell(5), P.SetDwell(450),
           P.SetPress(10, 10, 14), P.SetPress(10, 10, 15), P.Pause(2))
    assert [a.status for a in m.take(P.Ack)] == [1, 1, 0, 0, 1, 1, 1, 1, 0, 0, 1, 0, 1]
    assert (m.fpga.scan_period, m.fpga.dwell, m.fpga.max_loops) == (300, 450, 3)


def test_pause_freezes_but_emergency_works():
    m = M()
    m.page(19, 4)
    m.send(P.Pause(1))
    m.take()
    m.advance(5000)
    assert cursors(m.take()) == []
    m.press(150)
    assert m.take() == []  # short press ignored
    m.fpga.switch_down()
    m.advance(3000)
    assert m.take() == [P.Emergency(1, 0)]
    m.fpga.switch_up()


def test_emergency_clear():
    m = M()
    m.page(1, 3)
    m.take()
    m.fpga.button_emergency()
    m._collect()
    assert m.take() == [P.Emergency(1, 1)]
    m.send(P.EmergencyClear())
    out = m.out
    assert m.take() == [P.Emergency(0, 2)]
    assert P.Ack(0x87, 0, 0) in out
    assert not m.fpga.emergency


def test_heartbeat_and_host_timeout():
    m = M()
    m.page(20, 4)
    m.take()
    m.advance(1000)
    hb = m.take(P.Heartbeat)
    assert hb and hb[-1].version == 3 and hb[-1].host_mode and hb[-1].scan_period == 15
    # stop pinging: drive the mock directly for > 5 s
    m.fpga.advance(5000)
    m._collect()
    assert not m.fpga.host_mode
    m.take()
    m.fpga.advance(5000)
    m._collect()
    assert cursors(m.take()) == []  # standalone: the scan engine stops


def test_ping_and_predict_query_ack():
    m = M()
    m.fpga.pred_table = [(i, i + 1, 0xFF) for i in range(64)]
    m.send(P.Ping(42), P.PredictQuery(5), P.PredictQuery(64))
    out = m.take(drop=(P.Heartbeat,))
    assert out == [P.Ack(0x81, 0, 42), P.Ack(0x88, 0, 5), P.PredictResult(5, 6, 0xFF),
                   P.Ack(0x88, P.ACK_BAD_VALUE, 64)]


def test_predict_query_uses_rom_table_or_bad_state():
    from intellicomm_backend.mock_fpga import load_pred_table

    table = load_pred_table()
    m = M()
    m.send(P.PredictQuery(0))
    res = m.take(P.PredictResult)
    if table is not None:  # rtl/mem/pred_top3.mem present -> same answer as the ROM
        assert res == [P.PredictResult(*table[0])]
    m2 = M()
    m2.fpga.pred_table = None  # PREDICTOR_EN = 0
    m2.send(P.PredictQuery(0))
    assert m2.take(P.Ack) == [P.Ack(0x88, P.ACK_BAD_STATE, 0)]  # §3.1.7
    assert m2.take(P.PredictResult) == []


# ---------------------------------------------------------------------------
# protocol-uart.md §3.1 clarifications (matched to rtl/scan_engine.v)
# ---------------------------------------------------------------------------
def test_3_1_1_very_long_press_started_in_wait_page_raises_emergency():
    m = M()
    m.page(30, 4)
    m.take()
    m.press(150)
    assert m.take() == [P.Select(30, 0, 0)]
    assert m.fpga.waiting
    m.fpga.switch_down()  # starts in WAIT_PAGE
    m.advance(3000)
    out = m.out
    assert m.take() == [P.Emergency(1, 0)]
    assert [s.event for s in out if isinstance(s, P.Switch)] == [P.SW_DOWN, P.SW_LONG_REACHED, P.SW_VERY_LONG]
    m.fpga.switch_up()
    m._collect()
    assert m.take(P.Switch) == []


def test_3_1_1_emergency_needs_host_mode():
    m = M()  # no page, no host mode yet
    m.fpga.switch_down()
    m.fpga.advance(3000)
    m._collect()
    out = m.out
    assert m.take(P.Emergency) == []
    assert P.SW_VERY_LONG in [s.event for s in out if isinstance(s, P.Switch)]  # always sent
    m.fpga.button_emergency()
    m._collect()
    assert m.take(P.Emergency) == []


def test_3_1_2_max_loops_returns_to_scanned_group():
    m = M()
    m.timing(5, 5, 1)
    m.page(31, 20, WORKED_GROUPS)
    m.advance(1000)  # group 0 -> 1 -> 2
    m.take()
    m.press(150)  # enter group 2 (items 10..15)
    assert m.take() == [P.Cursor(31, 1, 10)]
    m.advance(500 * 6)
    assert cursors(m.take()) == [(1, 11), (1, 12), (1, 13), (1, 14), (1, 15), (0, 2)]


def test_3_1_3_fallback_recommits_top_level_with_dwell_and_keeps_idle_disarmed():
    m = M()
    m.timing(5, 20, 1)  # 500 ms steps, 2 s dwell, 1 loop
    m.page(32, 3)
    m.advance(2000 + 500 + 500)  # one full pass -> IDLE
    assert m.take(P.Idle) == [P.Idle(32)]
    m.press(150)  # select -> WAIT_PAGE (this press also re-arms IDLE)
    m.take()
    m.advance(3000)
    assert m.take() == [P.Cursor(32, 1, 0)]
    m.advance(1990)
    assert m.take() == []  # first-item dwell after the re-commit
    m.advance(10)
    assert m.take() == [P.Cursor(32, 1, 1)]


def test_3_1_3_fallback_does_not_rearm_idle():
    m = M()
    m.timing(5, 5, 1)
    m.page(33, 3)
    m.advance(1500)
    assert m.take(P.Idle) == [P.Idle(33)]
    # BTNR enters WAIT_PAGE without resetting loops (BTNL now re-arms IDLE, §3.2)
    m.fpga.button_emergency()
    m._collect()
    m.take()
    m.advance(3000 + 1500 * 3)
    assert m.take(P.Idle) == []


def test_3_1_4_staging_cleared_only_by_successful_set_page():
    m = M()
    m.send(P.SetGroup(0, 0, 2), P.SetGroup(1, 2, 2), P.SetPage(34, 4, 2))
    assert m.take(P.Ack)[-1] == P.Ack(0x83, 0, 34)
    m.send(P.SetPage(35, 4, 2))  # groups must be staged again
    assert m.take(P.Ack)[-1] == P.Ack(0x83, P.ACK_BAD_VALUE, 35)
    assert m.fpga.token == 34


def test_3_1_5_rejected_press_resets_loops_and_rearms_idle():
    m = M()
    m.timing(5, 5, 1)
    m.page(36, 3)
    m.advance(1500)
    assert m.take(P.Idle) == [P.Idle(36)]
    m.advance(500)  # cursor 1, one step into the next pass
    m.take()
    m.press(50)  # rejected, but it re-arms IDLE and restarts the pass count
    assert [s.event for s in m.take(P.Switch)] == [P.SW_DOWN, P.SW_REJECTED]
    m.advance(500 * 2)
    assert m.take(P.Idle) == []  # only 2 of 3 steps since the press
    m.advance(500)
    assert m.take(P.Idle) == [P.Idle(36)]


def test_3_1_5_ignored_press_does_not_reset_loops():
    m = M()
    m.timing(5, 5, 1)
    m.send(P.Pause(1))
    m.page(37, 3)
    m.press(50)  # starts while paused: ignored
    m.send(P.Pause(0))
    m.take()
    m.advance(1500)
    assert m.take(P.Idle) == [P.Idle(37)]


def test_3_1_6_host_mode_rules():
    m = M()
    m.send(P.SetGroup(0, 0, 9), P.SetPage(1, 4, 1))  # invalid page
    assert not m.fpga.host_mode
    m.send(P.Ping(1))
    assert not m.fpga.host_mode  # PING keeps host mode alive but does not enter it
    m.page(38, 3)
    m.send(P.Pause(1))
    assert m.fpga.host_mode and m.fpga.paused
    m.send(P.SetMode(0))  # leaving host mode drops the page and clears PAUSE
    assert not m.fpga.host_mode and not m.fpga.paused and not m.fpga.has_page
    m.send(P.SetMode(1))
    m.take()
    m.advance(5000)
    assert cursors(m.take()) == []  # host mode again, but no page until SET_PAGE


def test_3_1_8_step_timer_freezes_while_held():
    m = M()
    m.send(P.SetPress(50, 10, 30))  # accept 500 ms so a 400 ms press is rejected
    m.page(39, 4)
    m.take()
    m.advance(2200)
    assert cursors(m.take()) == [(1, 1)]
    m.advance(1000)
    m.press(400)  # frozen for 400 ms
    m.take()
    m.advance(490)
    assert cursors(m.take()) == []
    m.advance(10)  # 1000 + 500 = 1500 ms of scanning time
    assert cursors(m.take()) == [(1, 2)]


def test_3_1_9_press_held_across_new_page_is_ignored():
    m = M()
    m.page(40, 4)
    m.take()
    m.fpga.switch_down()
    m.advance(50)
    m.page(41, 4)
    m.advance(100)
    m.fpga.switch_up()
    m._collect()
    out = m.out
    assert m.take() == [P.Cursor(41, 1, 0)]  # no SELECT
    assert [s.event for s in out if isinstance(s, P.Switch)] == [P.SW_DOWN, P.SW_SHORT]


def test_3_1_10_dwell_on_first_position_of_every_level():
    m = M()
    m.page(42, 20, WORKED_GROUPS)
    m.take()
    m.advance(2190)
    assert m.take() == []  # group 0: dwell
    m.advance(10)
    assert m.take() == [P.Cursor(42, 0, 1)]
    m.advance(1500)  # group 1 -> 2: normal period
    assert m.take() == [P.Cursor(42, 0, 2)]
    m.press(150)  # enter group 2 at item 10: dwell again
    assert m.take() == [P.Cursor(42, 1, 10)]
    m.advance(2190)
    assert m.take() == []
    m.advance(10)
    assert m.take() == [P.Cursor(42, 1, 11)]


def test_thresholds_match_switch_input_rtl():
    m = M()
    m.page(43, 4)
    m.take()
    m.press(90)  # 9 ticks < accept 10
    assert m.take(P.Switch)[-1] == P.Switch(P.SW_REJECTED, 9)
    m.press(100)  # 10 ticks == accept -> short
    assert m.take(P.Switch)[-1] == P.Switch(P.SW_SHORT, 10)
    m.take()
    m.page(44, 4)
    m.take()
    m.press(1000)  # exactly long -> long_reached + long
    sw = m.take(P.Switch)
    assert P.Switch(P.SW_LONG_REACHED, 100) in sw and sw[-1] == P.Switch(P.SW_LONG, 100)


# ---------------------------------------------------------------------------
# protocol v3: slow/optional auto-advance and board buttons (§3, §3.2, §5)
# ---------------------------------------------------------------------------
def test_v3_reset_defaults_and_heartbeat_saturation():
    m = M(period=None)  # no timing commands: reset defaults
    assert (m.fpga.scan_period, m.fpga.dwell, m.fpga.max_loops) == (300, 300, 3)
    assert (m.fpga.accept, m.fpga.long, m.fpga.very_long) == (10, 10, 30)
    m.advance(1000)
    hb = m.take(P.Heartbeat)[-1]
    assert hb.version == 3 and hb.scan_period == 255  # 300 saturated at 255
    m.send(P.SetScan(0, 3))
    m.advance(1000)
    assert m.take(P.Heartbeat)[-1].scan_period == 0


def test_v3_set_scan_ack_echoes_high_byte():
    m = M(period=None)
    m.send(P.SetScan(300, 3), P.SetDwell(450))
    assert m.take(P.Ack) == [P.Ack(0x84, 0, 0x01), P.Ack(0x8A, 0, 0x01)]


def test_v3_period_zero_no_auto_advance_and_no_idle():
    m = M(period=0, dwell=5, loops=1)
    m.page(50, 3)
    m.take()
    m.advance(120_000)
    assert m.take() == []  # no CURSOR, no IDLE


def test_v3_btnd_btnu_step_and_wrap():
    m = M(period=0, dwell=5, loops=1)
    m.page(51, 3)
    m.take()
    m.fpga.button_down()
    m.fpga.button_down()
    m.fpga.button_down()  # wraps 2 -> 0
    m.fpga.button_up()  # wraps 0 -> 2
    m._collect()
    assert cursors(m.take()) == [(1, 1), (1, 2), (1, 0), (1, 2)]


def test_v3_buttons_step_inside_a_group_and_at_group_level():
    m = M(period=0, dwell=5, loops=1)
    m.page(52, 20, WORKED_GROUPS)
    m.take()
    m.fpga.button_up()  # group 0 -> 3 (wrap)
    m.fpga.button_select()  # enter group 3 (items 16..19)
    m.fpga.button_up()  # 16 -> 19 (wraps inside the group)
    m._collect()
    assert cursors(m.take()) == [(0, 3), (1, 16), (1, 19)]


def test_v3_button_move_restarts_step_timer():
    m = M(period=5, dwell=20, loops=3)
    m.page(53, 4)
    m.take()
    m.advance(2000)
    assert cursors(m.take()) == [(1, 1)]
    m.advance(400)  # 400 of 500 ms into the step at item 1
    m.fpga.button_down()  # -> item 2, timer restarted
    m._collect()
    assert cursors(m.take()) == [(1, 2)]
    m.advance(490)
    assert m.take() == []
    m.advance(10)
    assert cursors(m.take()) == [(1, 3)]
    m.fpga.button_down()  # -> item 0: a full first-item dwell before auto-advance
    m._collect()
    m.take()
    m.advance(1990)
    assert m.take() == []
    m.advance(10)
    assert cursors(m.take()) == [(1, 1)]


def test_v3_button_press_resets_loops_and_rearms_idle():
    m = M(period=5, dwell=5, loops=1)
    m.page(54, 3)
    m.advance(1500)
    assert m.take(P.Idle) == [P.Idle(54)]
    m.advance(500)  # one step into the next pass
    m.fpga.button_down()  # re-arms IDLE and restarts the pass count
    m._collect()
    m.take()
    m.advance(1000)
    assert m.take(P.Idle) == []
    m.advance(500)
    assert m.take(P.Idle) == [P.Idle(54)]


def test_v3_btnc_is_short_press_with_source_1():
    m = M(period=0, dwell=5, loops=1)
    m.page(55, 7, [(0, 1), (1, 6)])
    m.take()
    m.fpga.button_select()  # 1-item group 0 -> SELECT(src 1)
    m._collect()
    assert m.take() == [P.Select(55, 0, 1)]
    m.page(56, 7, [(0, 1), (1, 6)])
    m.fpga.button_down()
    m.fpga.button_select()  # enter group 1 at item 1
    m.fpga.button_down()
    m.fpga.button_select()  # select item 2
    m._collect()
    assert m.take() == [P.Cursor(56, 0, 0), P.Cursor(56, 0, 1), P.Cursor(56, 1, 1),
                        P.Cursor(56, 1, 2), P.Select(56, 2, 1)]
    assert m.take(P.Switch) == []  # buttons never produce SWITCH frames


def test_v3_btnl_is_long_press_with_source_1():
    m = M(period=0, dwell=5, loops=1)
    m.page(57, 20, WORKED_GROUPS)
    m.fpga.button_down()
    m.fpga.button_select()  # into group 1
    m._collect()
    m.take()
    m.fpga.button_back()  # in a group -> GROUP level, cursor on that group
    m._collect()
    assert m.take() == [P.Cursor(57, 0, 1)]
    m.fpga.button_back()  # at top level -> BACK(src 1)
    m._collect()
    assert m.take() == [P.Back(57, 1)]
    assert m.fpga.waiting


def test_v3_buttons_ignored_in_wait_page_and_pause_but_btnr_works():
    m = M(period=0, dwell=5, loops=1)
    m.page(58, 4)
    m.fpga.button_select()
    m._collect()
    m.take()
    assert m.fpga.waiting
    for b in ("up", "down", "select", "back"):
        m.fpga.press_button(b)
    m._collect()
    assert m.take() == []
    m.fpga.press_button("emergency")
    m._collect()
    assert m.take() == [P.Emergency(1, 1)]

    m = M(period=0, dwell=5, loops=1)
    m.page(59, 4)
    m.send(P.Pause(1))
    m.take()
    for b in ("up", "down", "select", "back"):
        m.fpga.press_button(b)
    m._collect()
    assert m.take() == []
    m.fpga.press_button("emergency")
    m._collect()
    assert m.take() == [P.Emergency(1, 1)]


def test_v3_switch_flag_reflects_external_switch_only():
    m = M(period=0, dwell=5, loops=1)
    m.page(60, 4)
    m.fpga.button_down()
    m.advance(1000)
    assert not m.take(P.Heartbeat)[-1].switch_down
    m.fpga.switch_down()
    m.advance(1000)
    assert m.take(P.Heartbeat)[-1].switch_down
    m.fpga.switch_up()


def test_v3_external_switch_still_works_with_buttons():
    m = M(period=0, dwell=5, loops=1)
    m.page(61, 4)
    m.fpga.button_down()
    m._collect()
    m.take()
    m.press(150)  # switch short press selects the button-chosen item
    assert m.take() == [P.Select(61, 1, 0)]
