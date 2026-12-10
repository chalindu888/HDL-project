# FPGA Assistive Communication Device

A menu-driven communication aid in Verilog for the Digilent Nexys A7-100T
(`xc7a100tcsg324-1`). No vendor IP is used.

## Requirements

| Tool | Used for |
|------|----------|
| [Icarus Verilog](https://steveicarus.github.io/iverilog/) (`iverilog`, `vvp`) | Local simulation |
| [GTKWave](https://gtkwave.sourceforge.net/) | Viewing the `.vcd` waveform (optional) |
| Xilinx Vivado | Synthesis, implementation, bitstream and programming |
| Digilent Nexys A7-100T board + USB cable | Running on hardware |

## Folder guide

| Path           | Contents |
|----------------|----------|
| `rtl/`         | Synthesizable Verilog (`top`, `debouncer`, `comm_fsm`, `message_mem`) |
| `sim/`         | Self-checking testbench |
| `constraints/` | Nexys A7-100T XDC template |
| `docs/`        | [Architecture notes](docs/architecture.md) |

## Controls

| Button       | Action |
|--------------|--------|
| BTNU / BTND  | Previous / next |
| BTNC         | Select / confirm |
| BTNL         | Back |
| BTNR         | Emergency |
| CPU RESET    | Reset |

## Message list

`msg_id = category * 6 + position`. The board currently shows only the numeric
ID; the text is stored in `rtl/message_mem.v`.

| Position | BASIC (0-5) | NEEDS (6-11) | HEALTH (12-17) | EMERGENCY (18-23) |
|----------|-------------|--------------|----------------|-------------------|
| 0        | 0 YES       | 6 WATER      | 12 MEDICINE    | 18 I NEED HELP    |
| 1        | 1 NO        | 7 FOOD       | 13 PAIN        | 19 HELP           |
| 2        | 2 THANK YOU | 8 TOILET     | 14 SEVERE PAIN | 20 CALL FAMILY    |
| 3        | 3 PLEASE    | 9 REST       | 15 CALL DOCTOR | 21 CANNOT BREATHE |
| 4        | 4 WAIT      | 10 TOO HOT   | 16 I FEEL SICK | 22 CHEST PAIN     |
| 5        | 5 HELLO     | 11 TOO COLD  | 17 I FEEL DIZZY | 23 I HAVE FALLEN |

## Local simulation (Icarus Verilog)

From the project root:

```sh
iverilog -g2001 -Wall -o tb_comm_fsm.vvp rtl/comm_fsm.v rtl/message_mem.v sim/tb_comm_fsm.v
vvp tb_comm_fsm.vvp
```

A good run ends with `TEST PASSED`. Waveforms are written to `tb_comm_fsm.vcd`
(open with GTKWave).

The testbench covers `comm_fsm` and `message_mem`. It does not cover `debouncer`
or `top`.

## Vivado lab build

1. **Create Project** > RTL Project, part `xc7a100tcsg324-1`.
2. **Add Design Sources:** all files in `rtl/`.
3. **Add Simulation Sources:** `sim/tb_comm_fsm.v`.
4. **Add Constraints:** `constraints/nexys_a7_100t.xdc`.
5. In each "Add" dialog, **untick "Copy sources into project"**. Vivado project
   folders are git-ignored, so edits to copied files would not be tracked.
6. Set `top` as the design top and `tb_comm_fsm` as the simulation top.
7. Run **Behavioral Simulation**, then `run all` in the Tcl console.
8. **Run Synthesis** > **Run Implementation** > **Generate Bitstream**.
9. Check the timing summary and DRC reports.
10. **Open Hardware Manager** > Open Target > Auto Connect > **Program Device**.

> Verify the pin assignments against the board schematic before programming.

## Hardware check list

- After reset, `LED[15:0]` is all off and the display reads state `0`, ID `00`.
- BTND in the main menu steps the category on `LED[6:5]`; the ID reads `06`.
- BTNC twice reaches the message view (`LED[8:7]` = `10`).
- A third BTNC confirms the message (`LED[9]` on).
- BTNR lights `LED[15]` from any state; the display reads state `3`, ID `18`.
- BTNL leaves emergency and returns to the main menu.

## Safety note

This is a course prototype. It is not a certified medical or emergency-alert
device and must not be relied on to summon help.
