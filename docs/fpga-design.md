# IntelliComm 2.0: FPGA design

Owner: Agent 3 (FPGA). This design implements [UART protocol v3](protocol-uart.md),
the normative contract. Where this document and the protocol disagree, the
protocol is correct.

Board: Digilent Nexys A7-100T (`xc7a100tcsg324-1`), 100 MHz clock.

In host mode the **board buttons are the user's main input** (protocol
§3.2). The external single switch on JA1 works at the same time. Auto-advance
is slow and optional: 0.5–30 s, or off. The default is 30 s.

## Status

| Item | Status |
|------|--------|
| RTL (Verilog-2001, `default_nettype none`, synchronous active-low reset, no vendor IP) | Written for protocol v3 |
| Icarus Verilog simulation (`python sim/run_all.py`) | **Passes**: lint with `-Wall` gives no messages, and all 5 self-checking testbenches pass |
| `rtl/mem/pred_top3.mem` | Loads with `$readmemh` in Icarus (64 entries, none undefined) |
| Vivado synthesis / implementation | **Not done.** Vivado is not installed on the development machine |
| Timing closure at 100 MHz | **Not checked** |
| Resource use | **Not measured** (see the estimate in §8) |
| Hardware test on a Nexys A7 | **Not done** |
| Pin assignments | New pins C4, D4 and C17 are copied from Digilent's `Nexys-A7-100T-Master.xdc`. Check them against your board revision before you program it |

## 1. Block diagram

```
 JA1 (C17, active low, PULLUP) ─► ~ ─► debouncer ─► ja_clean = sw_level (JA1 only)
                                                          │
                                                          ▼
                                                    switch_input ──SWITCH events─────────┐
                                                    (down/short/long/very_long/            │
                                                     rejected/long_reached, hold time)     │
                                                          │ short/long/very_long          │
 BTNU/D/C/L/R ─► debouncer ×5 ─┬─ press edges, host ──►  scan_engine ──CURSOR/SELECT/BACK/ │
                               │  (D next, U prev,       (host mode)    EMERGENCY/IDLE ───┤
                               │   C select, L back,        ▲                              ▼
                               │   R emergency)             │ SET_GROUP/SET_PAGE/   event_encoder
                               │                            │ EMERGENCY_CLEAR/cfg   (priority, FIFOs,
                               ▼ levels, standalone         │                        HEARTBEAT 1 s)
                       comm_fsm + message_mem [v1] ◄─ legacy adapter (JA1)   ▲   ▲      │
                       (standalone mode)                    │                │   │      ▼
                               │ msg_confirmed/state ── LEGACY_SPEAK/STATE ──┘   │   frame_tx
                               ▼                            │                    │      │
                         LED / 7-seg ◄── host or standalone │     ACK ───────────┘      │
                                                            │                           ▼
 UART_TXD_IN (C4) ─► uart_rx ─► frame_rx ─► cmd_decoder ────┴─► predictor_rom ─►    uart_tx ─► UART_RXD_OUT (D4)
                                            (host mode, 5 s keepalive,
                                             SET_SCAN/SET_DWELL/SET_PRESS)

 tick_gen: one 10 ms tick, shared by switch_input, scan_engine, cmd_decoder,
           event_encoder and the legacy adapter.
```

## 2. Modules

| File | Module | Purpose |
|------|--------|---------|
| `rtl/top.v` | `top` | Board wiring, mode selection, button press edges, LEDs, 7-segment display |
| `rtl/debouncer.v` | `debouncer` | Unchanged from v1. 2-FF synchronizer and stability counter (also used for JA1) |
| `rtl/comm_fsm.v` | `comm_fsm` | Unchanged from v1. Standalone 4-state menu |
| `rtl/message_mem.v` | `message_mem` | Unchanged from v1. 24 fixed messages |
| `rtl/tick_gen.v` | `tick_gen` | 10 ms tick |
| `rtl/switch_input.v` | `switch_input` | Hold timer and press classification for JA1 (§3) |
| `rtl/scan_engine.v` | `scan_engine` | Page storage and validation, GROUP/ITEM scanning, board-button actions, WAIT_PAGE, pause, emergency latch (§3, §3.1, §3.2) |
| `rtl/uart_rx.v` | `uart_rx` | 8N1 receiver: 2-FF sync, mid-bit sampling, false-start and framing checks |
| `rtl/uart_tx.v` | `uart_tx` | 8N1 transmitter |
| `rtl/frame_rx.v` | `frame_rx` | Turns bytes into validated PC frames (A5, TYPE 0x81–0x8A, CHK). Uses a sliding 6-byte window and resyncs on the next A5 |
| `rtl/cmd_decoder.v` | `cmd_decoder` | Runs PC commands and checks their ranges, sends ACK (status 0/1/2), handles host mode and the 5 s timeout, and holds the runtime settings |
| `rtl/event_encoder.v` | `event_encoder` | Holds pending events and sends them in §4 priority order. Builds the HEARTBEAT |
| `rtl/sync_fifo.v` | `sync_fifo` | Small FIFO used by `event_encoder` |
| `rtl/frame_tx.v` | `frame_tx` | Sends `A5 TYPE B1 B2 B3 CHK` through `uart_tx` |
| `rtl/predictor_rom.v` | `predictor_rom` | Optional 64 × 24-bit next-word ROM (`$readmemh`) for `PREDICT_QUERY` |

### Parameters (`top`)

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `DEBOUNCE_CYCLES` | 1,000,000 | 10 ms debounce (buttons and JA1) |
| `SCAN_BITS` | 19 | 7-segment multiplex rate (v1) |
| `CLKS_PER_TICK` | 1,000,000 | 10 ms protocol tick |
| `CLKS_PER_BIT` | 868 | 115200 baud at 100 MHz (actual rate 115207, +0.006 %) |
| `PREDICTOR_EN` | 1 | 0 removes the ROM. `PREDICT_QUERY` then gets ACK status 2 |
| `MEM_FILE` | `"pred_top3.mem"` | `$readmemh` file for the predictor |
| `LEGACY_ADAPTER` | 1 | 0 turns off the standalone single-switch adapter |

These times are fixed in the RTL as tick counts, following the protocol:

- WAIT_PAGE fallback: 300 ticks (3 s)
- host timeout: 500 ticks (5 s)
- heartbeat: 100 ticks (1 s)

**Runtime settings** (protocol v3 §5) and their reset defaults:

| Setting | Units | Range | Reset default |
|---------|-------|-------|---------------|
| scan period | 100 ms | 0 = off, or 5–300 | 300 (30 s) |
| first-item dwell | 100 ms | 5–450 | 300 (30 s) |
| loops | – | 1–9 | 3 |
| accept | 10 ms | – | 10 (100 ms) |
| long | 100 ms | – | 10 (1.0 s) |
| very long | 100 ms | – | 30 (3.0 s) |

The timers are 13 bits wide, enough for 4500 ticks (45 s).

## 3. Behaviour notes (how the RTL reads the contract)

### Board buttons in host mode (§3.2)

Each button is debounced and acts once, on the press edge. A held button
does not repeat.

| Button | Action |
|--------|--------|
| BTND | Next: cursor + 1 at the current level, with wrap. Sends `CURSOR` and restarts the step timer |
| BTNU | Previous: cursor − 1 at the current level, with wrap. Sends `CURSOR` and restarts the step timer |
| BTNC | Exactly a switch **short press**: enter the group, select a 1-item group, or select the item. `SELECT` source = 1 |
| BTNL | Exactly a switch **long press**: in a group, return to GROUP level on that group. Otherwise `BACK` with source 1 |
| BTNR | `EMERGENCY(1, source 1)`. Works in every state, including WAIT_PAGE, PAUSE and no page |

Rules for these buttons:

- BTND, BTNU, BTNC and BTNL are ignored in WAIT_PAGE, during PAUSE, and when
  no page is loaded.
- Any of these buttons, when it acts, resets the `max_loops` counter and
  re-arms `IDLE`.
- After a BTND or BTNU move, the next automatic step waits a full
  `scan_period`, or `first_item_dwell` if the cursor is on the first
  position of the level.
- BTNC is **not** an input of `switch_input`. `SWITCH` frames, HEARTBEAT
  flag b4 and LED 12 show only JA1.
- In host mode `comm_fsm` gets no button inputs, so its state is frozen.

### Switch and scanning

- **Switch classification (JA1).** The hold time is counted in 10 ms ticks
  while the switch is down. The result on release:
  - `held < accept` → *rejected*
  - `held < long×10` → *short*
  - anything longer → *long*

  *Very long* fires while the switch is still held, on the tick where the
  hold time reaches `very_long×10`. Nothing is reported for the rest of
  that press. *long_reached* fires while held, when the hold time equals
  `long×10`. Every event is also sent as a `SWITCH` frame, in both modes.
- **Step timing.** The first-item dwell applies whenever the cursor is on the
  first position of the current level (§3.1 rule 10). Every other step uses
  `scan_period`. The step timer freezes while JA1 is held or while PAUSE is
  on; it does not restart (rule 8).
- **`scan_period = 0`** turns auto-advance off. The cursor then moves only on
  BTND/BTNU (or a level change), and `max_loops`/`IDLE` never fire.
- **max_loops.** A full pass is "level length" steps with no press. Any
  non-ignored JA1 press, including a rejected one, and any acting button
  restarts the count (rule 5).
  - At ITEM level of a grouped page, the step that completes pass
    `max_loops` returns to GROUP level on the scanned group (rule 2).
  - At the top level it sends `IDLE` once.
- **WAIT_PAGE fallback.** After 3 s with no valid `SET_PAGE`, the old page is
  re-committed from the top level: cursor 0, dwell, and a `CURSOR` frame
  (rule 3).
- **Staged groups.** Every successful `SET_PAGE` clears them (rule 4).
- **Emergency** works in every state while in host mode. This includes
  presses that start in WAIT_PAGE or during PAUSE (rule 1). If a host clear
  and a raise arrive on the same clock, `EMERGENCY(0)` is sent first and
  `EMERGENCY(1)` on the next clock, so the emergency stays latched.
- **A press that spans a new page commit is ignored** (rule 9).

### Host link

- **Host mode.** A valid `SET_PAGE` or `SET_MODE(1)` enters host mode (rule 6).
  Any valid PC frame restarts the 5 s timer. Leaving host mode, by timeout
  or `SET_MODE(0)`, drops the page and clears PAUSE. The settings are kept.
- **SET_SCAN** takes a 16-bit period in B1:B2 (0, or 5–300) and loops in B3
  (1–9). **SET_DWELL** (0x8A) takes a 16-bit dwell in B1:B2 (5–450). An out-of-range
  value gives ACK status 1 and changes nothing. The ACK echoes B1, the high
  byte.
- **ACK.** Each command gets one ACK. It is delayed by one clock so that it
  reaches the encoder on the same clock as the engine's response. As a
  result, `EMERGENCY(0)` goes before the ACK of `EMERGENCY_CLEAR`, and the
  ACK of `SET_PAGE` goes before its `CURSOR`. Status 2 is used only for
  `PREDICT_QUERY` when `PREDICTOR_EN = 0` (rule 7).
- **Transmit queueing.**
  - EMERGENCY, SELECT/BACK, ACK and SWITCH each have a 4-deep FIFO.
  - CURSOR has one slot that a newer CURSOR overwrites.
  - IDLE, LEGACY_SPEAK, LEGACY_STATE and PREDICT_RESULT have one slot each.
  - A sticky `enc_overflow` signal, checked in simulation, would show a
    refused push.
- **HEARTBEAT** (every 1 s, in both modes):
  - B1 = 3 (protocol version).
  - B2 flags: b0 `host_mode`, b1 `paused`, b2 emergency (the scan-engine
    latch, or the `comm_fsm` emergency state in standalone mode),
    b3 `wait_page`, b4 JA1 down.
  - B3 = scan period capped at 255 (so 300 is sent as 255, and 0 means off).

### Standalone mode

- **Standalone mode is unchanged from v1.** `comm_fsm` gets the debounced
  button levels exactly as before.
  - `LEGACY_SPEAK(msg_id, source)` is sent on each rising edge of
    `msg_confirmed`.
  - `LEGACY_STATE(state, cat_id, msg_id)` is sent on every change.
- **Legacy single-switch adapter** (standalone mode, JA1 only).
  - It stays inactive until the first JA1 press in standalone mode.
  - Once active, it sends a `down` pulse every `scan_period`, or none when
    the period is 0. The scan pauses while JA1 is held.
  - A short press is `select`, a long press is `back`, and a very long press
    is `emergency`.

## 4. LEDs and 7-segment display

### Standalone mode (unchanged from v1)

| LED | Meaning |
|-----|---------|
| 4:0 | message ID (binary, 0–23) |
| 6:5 | category ID |
| 8:7 | `comm_fsm` state |
| 9 | message confirmed |
| 14:10 | debounced buttons {BTNR, BTNL, BTNC, BTNU, BTND} |
| 15 | emergency (`comm_fsm` S_EMERGENCY) |

7-segment: digit 3 = FSM state, digit 2 is blank, digits 1–0 = message ID
00–23. The decimal point is off.

### Host mode

| LED | Meaning |
|-----|---------|
| 7:0 | cursor index (binary) |
| 8 | level (0 group, 1 item) |
| 9 | WAIT_PAGE |
| 10 | paused by the host |
| 11 | page valid |
| 12 | **external switch (JA1) down**. BTNC does not light it |
| 13 | toggles on every valid PC frame (blinks with the 1 s PING) |
| 14 | host mode (always 1 here) |
| 15 | emergency latched |

7-segment:

- Digit 3 shows the level (0/1) with its **decimal point lit**, which marks
  host mode.
- Digits 2–0 show the cursor index 000–255, or `---` when no page is loaded.
- Digits 7–4 are off in both modes.

## 5. External switch wiring

- Use a standard 3.5 mm mono accessibility switch (normally open).
- Connect the **tip to JA1** (Pmod JA pin 1, FPGA pin C17) and the
  **sleeve to a JA GND pin**.
- JA1 is active low. The internal pull-up (`PULLUP true` in the XDC) holds it
  high while the switch is open, and the RTL inverts it.
- **Never connect the switch or the jack to VCC or 3.3 V.** The switch must
  only short JA1 to GND.
- Before wiring, check the Pmod JA pinout (signal, GND and VCC pin positions)
  in the Nexys A7 reference manual for your board revision.
- JA1 is debounced (10 ms) like the buttons.

## 6. Running the simulations

You need Icarus Verilog (`iverilog`, `vvp`) and Python 3 (standard library
only).

```
python sim/run_all.py
```

The script:

1. compiles `rtl/*.v` together with `iverilog -g2001 -Wall` and fails on any
   error or warning
2. compiles each testbench with `-g2001 -Wall` into `sim/out/` (git-ignored)
3. runs each one with `vvp` from `sim/out/`, so the `.vcd` files go there
4. fails unless the output contains `TEST PASSED (N checks)`.

`sim/tb_cosim.v` and `tests/` come from another agent. `run_all.py` does
not run them.

| Testbench | Covers |
|-----------|--------|
| `tb_comm_fsm` | v1 menu FSM and message ROM (59 checks, unchanged) |
| `tb_switch_input` | Every press class; accept/long/very-long boundaries; very long firing while held; runtime threshold changes; protocol defaults |
| `tb_scan_engine` | Invalid pages; flat and grouped pages; dwell and period timing; wrap; IDLE once; WAIT_PAGE (presses ignored, 3 s fallback); 1-item groups; max_loops at both levels; pause while held; long press; BTND/BTNU wrap at both levels and timer restart (period, or dwell at position 0); BTNC = short and BTNL = long (source 1); buttons ignored in WAIT_PAGE and PAUSE while BTNR works; a button resets max_loops; period 0 (no auto-advance, no IDLE, buttons still move); emergencies; disable |
| `tb_uart` | tx→rx loopback; 10-bit frame length; bad stop bit; false start |
| `tb_top_host` | Full top level through its pins, with a UART model of the PC. Covers the v3 reset defaults (30 s dwell and period timed; HEARTBEAT `A5 01 03 00 FF FD`); the §6 worked example byte for byte; all board buttons; BTNC not being the switch (no SWITCH frames, LED 12 off); buttons ignored in WAIT_PAGE and PAUSE while BTNR works; the SET_SCAN example `A5 84 01 2C 03 AA`; SET_SCAN/SET_DWELL ranges (status 1 and no change); period 0; resync; PAUSE; PREDICT; SET_MODE; the 5 s timeout; standalone LED map; LEGACY frames; the legacy adapter |

`tb_top_host` uses `CLKS_PER_TICK=200`, `CLKS_PER_BIT=8` and
`DEBOUNCE_CYCLES=4`. One UART frame therefore lasts about 2.4 ticks, and
the timing checks allow ±1 frame of queueing. `tb_scan_engine` checks the
exact tick timing.

## 7. Building in Vivado (not done yet)

1. Create an RTL project for part `xc7a100tcsg324-1`.
2. Add every `rtl/*.v` file as a design source:
   - `top.v`, `debouncer.v`, `comm_fsm.v`, `message_mem.v`
   - `tick_gen.v`, `switch_input.v`, `scan_engine.v`
   - `uart_rx.v`, `uart_tx.v`, `frame_rx.v`, `cmd_decoder.v`
   - `event_encoder.v`, `sync_fifo.v`, `frame_tx.v`, `predictor_rom.v`

   Set `top` as the top module.
3. Add `rtl/mem/pred_top3.mem` as a design source. Vivado then finds it by
   name (`MEM_FILE = "pred_top3.mem"`). Without the file, set
   `PREDICTOR_EN = 0` (a generic).
4. Add `constraints/nexys_a7_100t.xdc`.
5. Run synthesis and implementation.
6. Check the timing report (WNS ≥ 0 at 10 ns) and the utilization report.
7. Generate the bitstream and program the board.
8. The PC backend opens the board's USB-UART COM port at 115200 8N1.

## 8. Resource notes (estimate only, not from synthesis)

The main storage elements:

- **Page configuration** in `scan_engine`: staged and committed
  `start`/`len` for 16 groups, 512 flip-flops in total.
- **Event FIFOs**: 4 FIFOs × 4 entries × 32 bits. Vivado may map these to
  distributed RAM.
- **Counters**: the 13-bit step timers and the other counters.
- **Predictor**: 64 × 24 bits.

Combinational logic:

- SET_PAGE validation checks all 16 groups at once.
- The cursor-to-decimal conversion divides by the constant 10.

Rough guess: under 2,000 LUTs and 1,500 flip-flops, a few percent of the
XC7A100T. A Vivado utilization report is needed to confirm this.

## 9. Known limitations

- Nothing has been synthesized, timed or tested on hardware.
- If a button is held while the mode changes, `comm_fsm` can see one rising
  edge. For example, holding BTNC while host mode times out produces one
  standalone *select*.
- The SWITCH FIFO is 4 deep. Four pending switch events would need several
  JA1 presses within about 2 ms, which the 10 ms debounce prevents.
- If two board buttons rise on the same clock, the engine runs one action
  in this priority order: select > back > next > prev.
