# Architecture

## Overview

An FPGA-based assistive communication device. A user who has difficulty speaking
picks a predefined message with five pushbuttons. A dedicated emergency button
overrides the menu from any state. The starter design shows the selection on the
LEDs and 7-segment display.

## Block diagram

```
BTNU/D/C/L/R --> debouncer x5 --> comm_fsm --category, msg_index--> message_mem
                                     |                                  |
                                     | state, flags               msg_id, msg_text
                                     v                                  v
                                   LED[15:0]  <------ top ------>  7-segment
CPU_RESETN --> reset synchronizer --> rst_n (all registers)
```

## Modules

| Module        | Role |
|---------------|------|
| `top`         | Board I/O, reset synchronizer, wiring, display multiplexing |
| `debouncer`   | 2-FF synchronizer and stability counter (default 10 ms) |
| `comm_fsm`    | Rising-edge detection and menu state machine |
| `message_mem` | Combinational ROM: 4 categories x 6 messages |

## State machine

| State (code)    | UP / DOWN       | SELECT (BTNC) | BACK (BTNL) |
|-----------------|-----------------|---------------|-------------|
| `MAIN_MENU` (0) | Change category | `CAT_MENU`    | -           |
| `CAT_MENU` (1)  | Change message  | `MSG_VIEW`    | `MAIN_MENU` |
| `MSG_VIEW` (2)  | -               | -             | `CAT_MENU`  |
| `EMERGENCY` (3) | Change message  | -             | `MAIN_MENU` |

- EMERGENCY (BTNR) enters `EMERGENCY` from any state and shows `HELP ME NOW`.
- Simultaneous presses: EMERGENCY > BACK > SELECT > UP > DOWN.
- Selection wraps around at both ends.
- Entering a category from `MAIN_MENU` starts at message 0.

**Emergency latency:** the FSM reacts on the first clock edge after the debounced
signal rises. From the physical press this is about 10 ms, because the emergency
button is debounced like the others to reject glitches.

## Messages

Message ID is two hex digits: category, then index.

| Index | 0x0_ BASIC | 0x1_ NEEDS     | 0x2_ HEALTH   | 0x3_ EMERGENCY |
|-------|------------|----------------|---------------|----------------|
| 0     | YES        | I NEED WATER   | I AM IN PAIN  | HELP ME NOW    |
| 1     | NO         | I AM HUNGRY    | I FEEL SICK   | CALL A DOCTOR  |
| 2     | HELLO      | I NEED TOILET  | I FEEL DIZZY  | CANNOT BREATHE |
| 3     | THANK YOU  | I WANT TO REST | NEED MEDICINE | CHEST PAIN     |
| 4     | PLEASE     | I AM TOO HOT   | HEADACHE      | I HAVE FALLEN  |
| 5     | GOODBYE    | I AM TOO COLD  | I FEEL BETTER | CALL MY FAMILY |

`msg_text` is 16 space-padded ASCII characters. It is not yet driven off-chip, so
synthesis will trim it and may warn about the unconnected logic.

## Debug outputs

| Output      | Meaning |
|-------------|---------|
| `LED[2:0]`  | Message index |
| `LED[4:3]`  | Category |
| `LED[6:5]`  | FSM state |
| `LED[7]`    | Message active (`MSG_VIEW` or `EMERGENCY`) |
| `LED[12:8]` | Debounced BTNR, BTNL, BTNC, BTNU, BTND (bit 12 down to bit 8) |
| `LED[15]`   | Emergency |
| Digit 3     | FSM state |
| Digits 1-0  | Message ID |

In `MAIN_MENU` the message ID reflects the highlighted category and the last
message index.

## Possible extensions

- Text output on an LCD/OLED or over UART.
- Audio playback or an audible emergency alarm.
- Alternative inputs (switch, sensor) for users who cannot press the buttons.
