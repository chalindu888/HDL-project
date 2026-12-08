# UART Protocol v3: FPGA ⇄ Python backend

Owner: **Agent 1** (architect). Implemented by Agent 3 (FPGA) and Agent 5 (backend).
Agents must not change this file. Raise proposed changes with Agent 1.

> **v3 (2026-12-08):** the board buttons are now the user's **main input**
> (step / select / back / emergency, see §3.2). Auto-advance is slow and
> optional: up to 30 s, or off. `SET_SCAN` carries a 16-bit period and a new
> `SET_DWELL` command exists. Every v2 rule not changed here still applies.

v2 replaced the v1 draft, which was never implemented. The FPGA is now a
**generic scan engine**. The backend describes the current page: how many
items it has and how they are grouped. The FPGA owns everything physical and
everything about timing:

- classifying presses on the switch
- scan timing and first-item dwell
- scanning groups, then items inside a group
- selection and back navigation inside a page
- emergency detection
- deciding when a page is idle

The backend never moves the cursor in hardware mode.

## 1. Physical layer

| Item | Value |
|------|-------|
| Link | On-board USB-UART (FTDI) |
| FPGA TX | port `UART_RXD_OUT`, pin **D4** (Digilent master XDC) |
| FPGA RX | port `UART_TXD_IN`, pin **C4** (Digilent master XDC) |
| Format | 115200 baud, 8N1, no flow control |
| Divisor | `CLKS_PER_BIT = 868` at 100 MHz (a parameter, so simulation can use a small value) |

## 2. Frame

Every frame, in both directions, is **exactly 6 bytes**:

```
byte  0     1     2   3   4   5
     A5   TYPE   B1  B2  B3  CHK        CHK = TYPE ^ B1 ^ B2 ^ B3
```

- A receiver that sees a bad CHK or an unknown TYPE drops the frame and
  re-synchronises on the next `0xA5`.
- Unused bytes are `0x00`. `0xFF` means "none".

## 3. Scan engine semantics (normative)

The FPGA and the backend's mock FPGA must both behave **exactly** like this.

**Page:** has `N` items (1–255) and `G` groups (0–16). Group `g` covers items
`start[g] … start[g]+len[g]-1`. If `G ≤ 1`, the page is *flat*: the engine
scans items directly.

**Levels:** `GROUP` (cursor = group index) and `ITEM` (cursor = absolute item index).

| Event | Behaviour |
|-------|-----------|
| New page committed (`SET_PAGE`) | Level = `GROUP` if `G ≥ 2`, else `ITEM`. Cursor = 0. Send `CURSOR`. The first step lasts `first_item_dwell`. Leave the waiting state |
| Scan step (auto-advance) | Cursor + 1 with wrap-around. Send `CURSOR`. Step time = `scan_period`, but `first_item_dwell` on item/group 0 of a level. **If `scan_period` = 0, auto-advance is off.** The cursor then moves only on BTNU/BTND, and `max_loops`/`IDLE` never fire |
| Switch held | Scanning **pauses** (the cursor does not advance) until release |
| **Short press** (release after `accept` and before `long`) | At `GROUP` level: if the group has 1 item, send `SELECT` for it, else enter `ITEM` level at the group's first item (dwell). At `ITEM` level: send `SELECT(token, index)` |
| **Long press** (release after `long` and before `very_long`) | At `ITEM` level in a grouped page: return to `GROUP` level with the cursor on that group. Otherwise send `BACK` |
| **Very long press** (held until `very_long` is reached, fires **without** waiting for release) | Send `EMERGENCY(1)`, latch the emergency LED. The rest of that press is ignored |
| Press shorter than `accept` | Ignored, and `SWITCH(rejected)` is sent |
| `max_loops` full passes with no press at `ITEM` level of a grouped page | Return to `GROUP` level |
| `max_loops` full passes with no press at the top level | Send `IDLE(token)` **once** and keep scanning |
| After sending `SELECT`, `BACK` or `EMERGENCY` | Enter **WAIT_PAGE**: no scanning, and presses that *start* in this state are ignored until release. Leave only when the next valid `SET_PAGE` commits. If no page arrives within 3 s, resume scanning the old page from level start |
| `PAUSE(1)` | Freeze the cursor and ignore presses, but still detect very long presses (emergency always works) |

### 3.1 Clarifications (v2.1, normative, decided by Agent 1 during integration)

1. **Emergency always works.** A very long press raises `EMERGENCY` even when
   the press started in WAIT_PAGE or during `PAUSE`. Apart from that, a press
   that starts in WAIT_PAGE has no effect. It still produces `SWITCH` frames,
   which are informational only.
2. When `max_loops` returns from ITEM to GROUP level, the cursor goes to the
   **group that was being scanned**, the same as a long press.
3. The WAIT_PAGE 3 s fallback re-commits the old page **from the top level**:
   level start, cursor 0, first-item dwell, and a `CURSOR` frame is sent.
4. Staged groups are **cleared by every successful `SET_PAGE`**. After a
   failed `SET_PAGE` the staging is undefined. The host must always send every
   `SET_GROUP` before every `SET_PAGE`.
5. **Any** press that is not ignored resets the `max_loops` pass counter and
   re-arms `IDLE`. This includes a rejected press: any switch activity shows
   the user is present. A new page also resets the counter.
6. Only a **valid** `SET_PAGE` enters host mode. Any valid frame keeps host
   mode alive.
7. `ACK` status 2 (bad state) is used for `PREDICT_QUERY` when the hardware
   predictor is disabled.
8. The step timer **freezes** while the switch is held. It is not restarted.
9. A press that is still held when a new page commits is ignored on release.
10. The first-item dwell applies to the first position of every level,
    including the first item of a group.

Timer base: a 10 ms tick (`CLKS_PER_TICK = 1_000_000`, a parameter so
simulation can use a small value).

**Host mode:** set by `SET_PAGE` or `SET_MODE(1)`. If no valid PC frame
arrives for **5 s**, the FPGA falls back to **standalone mode**. In standalone
mode the original `comm_fsm` + `message_mem` (24 fixed messages) are driven by
the onboard buttons. Optionally a single switch also drives them, through a
legacy adapter: a scan tick sends `down`, a short press `select`, a long press
`back`, and a very long press `emergency`. The device stays usable with no laptop.

### 3.2 Board buttons: the user's main input (v3, normative)

In host mode the five Nexys A7 buttons are a full **user input device**.
Each button is debounced and acts **once, on the press edge**. Holding a
button does not repeat it.

| Button | Action | Frames |
|--------|--------|--------|
| **BTND** | Next: cursor + 1 at the current level (wraps) | `CURSOR` |
| **BTNU** | Previous: cursor − 1 at the current level (wraps) | `CURSOR` |
| **BTNC** | Select: exactly the same as a switch **short press** at the current cursor. A group is entered, or a 1-item group is selected. An item is selected | `CURSOR` or `SELECT(source 1)` |
| **BTNL** | Back: exactly the same as a switch **long press**. In a group, return to group level. Otherwise `BACK` | `CURSOR` or `BACK(source 1)` |
| **BTNR** | Emergency | `EMERGENCY(1, source 1)` |

Rules:

- **BTNU/BTND restart the step timer.** After a manual move the highlight
  stays for a full `scan_period` (or `first_item_dwell` on position 0) before
  auto-advance moves it again. Any button press also resets the `max_loops`
  counter and re-arms `IDLE`.
- In **WAIT_PAGE** and while **PAUSE**d, BTNU/BTND/BTNC/BTNL are ignored.
  **BTNR always works.**
- **BTNC is no longer ORed into the switch input.** `switch_input`, the
  `SWITCH` frames, HEARTBEAT flag b4 and the "switch down" LED reflect the
  **external switch (JA1) only**. The external single switch keeps the
  tap / long / very-long semantics of §3, so both input methods work at the
  same time.
- Standalone mode (no laptop) is unchanged: the original v1 button menu.
- **v3.1 rulings (integration):**
  - If several actions arrive on the same clock, **one** action runs, in the
    order select (BTNC or switch short press) > back (BTNL or switch long
    press) > next (BTND) > previous (BTNU). BTNR emergency is always handled.
  - Buttons act even while the external switch is held. That held press is
    still classified normally.
  - A button press that is ignored (in WAIT_PAGE, while paused, or with no
    page) does not reset `max_loops`.
  - `SET_SCAN` always needs loops 1–9, even when the period is 0.
  - HEARTBEAT B3 saturates at 255. The backend uses its own settings for the
    real period.

## 4. FPGA → PC frames

| TYPE | Name | B1 | B2 | B3 | When |
|------|------|----|----|----|------|
| `0x01` | `HEARTBEAT` | protocol version `3` | flags: b0 host_mode, b1 paused, b2 emergency_latched, b3 wait_page, b4 switch_down (JA1) | scan period in 100 ms units, **saturated at 255** (`0` = auto-advance off). Informational only | every 1 s |
| `0x02` | `CURSOR` | page token | level (`0` group, `1` item) | index | every cursor change |
| `0x03` | `SELECT` | page token | item index | source (`0` switch, `1` onboard button) | short press at item level, or on a 1-item group |
| `0x04` | `BACK` | page token | source (`0` long press, `1` BTNL) | 0 | see §3 |
| `0x05` | `EMERGENCY` | `1` raised / `0` cleared | source (`0` switch, `1` BTNR, `2` host clear) | 0 | very long press, BTNR, or `EMERGENCY_CLEAR` |
| `0x06` | `SWITCH` | event: `1` down, `2` short, `3` long, `4` very_long, `5` rejected, `6` long_reached | held time (10 ms units), high byte | low byte | every switch event (UI feedback, statistics) |
| `0x07` | `ACK` | command TYPE | status `0` ok, `1` bad value, `2` bad state | echo of command B1 | reply to every PC command |
| `0x08` | `LEGACY_SPEAK` | msg_id 0–23 | source (`0` switch, `1` button) | 0 | standalone mode: rising edge of `msg_confirmed` |
| `0x09` | `PREDICT_RESULT` | top-1 FPGA word index | top-2 | top-3 (`FF` = none) | reply to `PREDICT_QUERY` |
| `0x0A` | `IDLE` | page token | 0 | 0 | see §3 |
| `0x0B` | `LEGACY_STATE` | comm_fsm state | cat_id | msg_id | standalone mode: on change (optional display) |

Transmit priority when events happen together:
`EMERGENCY` > `SELECT`/`BACK` > `ACK` > `CURSOR` > `SWITCH` > `IDLE`/legacy > `PREDICT_RESULT` > `HEARTBEAT`.
`EMERGENCY`, `SELECT` and `BACK` must never be dropped. A pending `CURSOR`
may be overwritten by a newer one.

## 5. PC → FPGA frames

| TYPE | Name | B1 | B2 | B3 | Effect |
|------|------|----|----|----|--------|
| `0x81` | `PING` | nonce | 0 | 0 | `ACK`. Also keeps host mode alive (the backend pings every 1 s) |
| `0x82` | `SET_GROUP` | group index 0–15 | start item | length 1–255 | Staged. Takes effect on the next `SET_PAGE` |
| `0x83` | `SET_PAGE` | page token | item count N (1–255) | group count G (0–16) | Validates the staged groups (`start+len ≤ N`, groups `0..G-1` defined). On success: commit and `ACK` ok. On failure: `ACK` status 1, and keep the old page |
| `0x84` | `SET_SCAN` | scan period, 100 ms units, **high byte** | **low byte**. Value `0` = auto-advance off, else **5–300** (0.5–30 s) | max loops (1–9) | `ACK`. Out of range → status 1 and no change |
| `0x85` | `SET_PRESS` | accept, 10 ms units (1–50) | long, 100 ms units (3–30) | very long, 100 ms units (must be ≥ long+5, ≤ 100) | `ACK` |
| `0x86` | `PAUSE` | `1` pause / `0` resume | 0 | 0 | `ACK` |
| `0x87` | `EMERGENCY_CLEAR` | 0 | 0 | 0 | Clears the latch, sends `EMERGENCY(0, source 2)` and `ACK` |
| `0x88` | `PREDICT_QUERY` | previous FPGA word index 0–63 | 0 | 0 | Replies with `PREDICT_RESULT` (optional hardware predictor) |
| `0x89` | `SET_MODE` | `0` standalone / `1` host | 0 | 0 | `ACK` |
| `0x8A` | `SET_DWELL` | first-item dwell, 100 ms units, high byte | low byte. Range **5–450** (0.5–45 s) | 0 | `ACK` (v3) |

Page tokens are 0–255 and increase by one (mod 256) on every new page.
The backend **must drop** `SELECT`/`BACK`/`CURSOR`/`IDLE` frames whose token
is not the current page's token. Stale events can then never trigger the
wrong item.

Defaults at reset (v3): scan period **300 (30 s)**, first-item dwell **300
(30 s)**, loops 3, accept 10 (100 ms), long 10 (1.0 s), very long 30 (3.0 s).

Example: `SET_SCAN` with 30 s and 3 loops is `A5 84 01 2C 03 AA`
(300 = `0x012C`, CHK = `84 ^ 01 ^ 2C ^ 03` = `AA`).

## 6. Worked example

The backend shows the sentence-builder page (token 7). It has 20 items in 4
groups: 0–3, 4–9, 10–15 and 16–19.

```
PC  -> A5 82 00 00 04 86     SET_GROUP 0 start 0 len 4
PC  -> A5 82 01 04 06 81     SET_GROUP 1 start 4 len 6
PC  -> A5 82 02 0A 06 8C     SET_GROUP 2 start 10 len 6
PC  -> A5 82 03 10 04 95     SET_GROUP 3 start 16 len 4
PC  -> A5 83 07 14 04 94     SET_PAGE token 7, N=20, G=4
FPGA-> A5 07 83 00 07 83     ACK ok
FPGA-> A5 02 07 00 00 05     CURSOR group 0
...  (user short-presses on group 1)
FPGA-> A5 02 07 01 04 00     CURSOR item 4
FPGA-> A5 03 07 04 00 00     SELECT token 7 item 4
```

## 7. Version

`HEARTBEAT.B1` is the protocol version (`3`). The backend refuses
hardware mode and reports an error if the version differs.
