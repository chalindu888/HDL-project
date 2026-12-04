# Architecture

## Overview

An FPGA-based assistive communication device. A user who has difficulty speaking
picks a predefined message with five pushbuttons. A dedicated emergency button
overrides the menu from any state. The starter design shows the selection on the
LEDs and 7-segment display.

## Block diagram

```
BTNU/D/C/L/R --> debouncer x5 --> comm_fsm ------- msg_id --------> message_mem
                                     |                                  |
                                     | state, flags                    msg_text
                                     v                                  v
                                   LED[15:0]  <------ top ------>  7-segment
CPU_RESETN --> reset synchronizer --> rst_n (synchronous, all registers)
```

## Modules

| Module        | Role |
|---------------|------|
| `top`         | Board I/O, reset synchronizer, wiring, display multiplexing |
| `debouncer`   | 2-FF synchronizer and stability counter (default 10 ms) |
| `comm_fsm`    | Rising-edge detection and menu state machine |
| `message_mem` | Combinational ROM: 24 messages, 6 per category |

## State machine

| State (code)      | UP / DOWN       | SELECT (BTNC) | BACK (BTNL)   |
|-------------------|-----------------|---------------|---------------|
| `S_MAIN_MENU` (0) | Change category | `S_CAT_MENU`  | -             |
| `S_CAT_MENU` (1)  | Change message  | `S_MSG_VIEW`  | `S_MAIN_MENU` |
| `S_MSG_VIEW` (2)  | -               | Confirm       | `S_CAT_MENU`  |
| `S_EMERGENCY` (3) | Change message  | -             | `S_MAIN_MENU` |

- EMERGENCY (BTNR) enters `S_EMERGENCY` from any state and shows `I NEED HELP`.
- Simultaneous presses: EMERGENCY > BACK > SELECT > UP > DOWN.
- Selection wraps around at both ends.
- Returning to the main menu resets the position to the category's first message.
- `msg_confirmed` stays set until BACK, EMERGENCY or reset.

**Emergency latency:** the FSM reacts on the first clock edge after the debounced
signal rises. From the physical press this is about 10 ms, because the emergency
button is debounced like the others to reject glitches.

**Reset:** `CPU_RESETN` passes through two flip-flops and is then used as a
synchronous active-low reset, so it needs a running clock.

## Messages

`msg_id = cat_id * 6 + position`

| Position | BASIC (0-5)  | NEEDS (6-11) | HEALTH (12-17)  | EMERGENCY (18-23)  |
|----------|--------------|--------------|-----------------|--------------------|
| 0        | 0 YES        | 6 WATER      | 12 MEDICINE     | 18 I NEED HELP     |
| 1        | 1 NO         | 7 FOOD       | 13 PAIN         | 19 HELP            |
| 2        | 2 THANK YOU  | 8 TOILET     | 14 SEVERE PAIN  | 20 CALL FAMILY     |
| 3        | 3 PLEASE     | 9 REST       | 15 CALL DOCTOR  | 21 CANNOT BREATHE  |
| 4        | 4 WAIT       | 10 TOO HOT   | 16 I FEEL SICK  | 22 CHEST PAIN      |
| 5        | 5 HELLO      | 11 TOO COLD  | 17 I FEEL DIZZY | 23 I HAVE FALLEN   |

`message_mem` also outputs `category_id`, a 4-character `cat_name_code`
(`BASC`, `NEED`, `HLTH`, `EMRG`), `is_emergency` and `msg_valid`. The text and
category outputs are not yet driven off-chip, so synthesis will trim them and
may warn about the unconnected logic.

## Debug outputs

| Output       | Meaning |
|--------------|---------|
| `LED[4:0]`   | Message ID (binary) |
| `LED[6:5]`   | Category ID |
| `LED[8:7]`   | FSM state |
| `LED[9]`     | Message confirmed |
| `LED[14:10]` | Debounced BTNR, BTNL, BTNC, BTNU, BTND (bit 14 down to bit 10) |
| `LED[15]`    | Emergency |
| Digit 3      | FSM state |
| Digits 1-0   | Message ID (decimal) |

## Possible extensions

- Text output on an LCD/OLED or over UART.
- Audio playback or an audible emergency alarm.
- Alternative inputs (switch, sensor) for users who cannot press the buttons.
