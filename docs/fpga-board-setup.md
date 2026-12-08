# FPGA Board Setup Guide: Nexys A7-100T in Hardware Mode

This guide takes you from a bare Nexys A7-100T to IntelliComm running in
**hardware mode**. In hardware mode the real FPGA scans and reads the real
switch, and the simulation is off.

> **Status, so you know what to expect:** the Verilog passes all 5 Icarus
> simulation testbenches. It has **not yet been synthesized in Vivado or run
> on a board**. Your first run through this guide *is* the hardware
> bring-up. Each stage below has a check, so if something is wrong you will
> know exactly which stage failed. Write your results in
> [Section 9](#9-bring-up-record).

The user settings and the live demonstration are in a separate document:
**[user-settings-and-demo.md](user-settings-and-demo.md)**.

---

## 1. What you need

| Item | Notes |
|------|-------|
| Digilent **Nexys A7-100T** | Part `xc7a100tcsg324-1` |
| Micro-USB cable | One cable carries power, programming (JTAG) **and** the UART link |
| Windows laptop | With this repository, Python and Node set up (see the [README](../README.md)) |
| **AMD Vivado** | Any recent version that supports Artix-7. The free Standard edition is fine |
| *Optional:* 3.5 mm accessibility switch | A normally-open "buddy button" type switch. **Not required.** The board's 5 buttons are the main input |
| *Optional:* 3.5 mm mono jack breakout and 2 jumper wires | To connect the switch to Pmod JA |
| Laptop speakers or a speaker | For speech output |

## 2. Board jumpers and power

1. Set the **programming-mode jumper** (JP1) to **JTAG**. The board is then
   programmed from Vivado each time it powers up.
2. Set the **power-source jumper** to **USB**.
3. Connect the micro-USB cable to the port labelled **PROG / UART**.
4. Switch the board **on** with the power switch. The power LED lights.

Check the jumper names and positions against the Nexys A7 reference manual
for your board revision.

## 3. Build the bitstream in Vivado

### 3.1 Create the project
1. **Vivado → Create Project → Next**.
2. Project name `intellicomm_vivado`. Put it **outside the repository folder**,
   or in a folder that `.gitignore` already covers.
3. Choose **RTL Project** and tick *Do not specify sources at this time* → **Next**.
4. Default part: search for **`xc7a100tcsg324-1`** and select it → **Next → Finish**.

### 3.2 Add the design sources
1. **Add Sources → Add or create design sources → Add Files**.
2. Select **every `.v` file in `rtl/`**:
   `top.v`, `debouncer.v`, `comm_fsm.v`, `message_mem.v`, `tick_gen.v`,
   `switch_input.v`, `scan_engine.v`, `uart_rx.v`, `uart_tx.v`,
   `frame_rx.v`, `cmd_decoder.v`, `event_encoder.v`, `sync_fifo.v`,
   `frame_tx.v`, `predictor_rom.v`.
3. Also add **`rtl/mem/pred_top3.mem`**. This is the word-prediction table
   read by `$readmemh`. Vivado lists it as a *Memory Initialization File*.
4. **Untick "Copy sources into project"**, so that your edits stay in git.
5. **Finish**.
6. In the Sources window, right-click **`top`** → **Set as Top** if it isn't
   already in bold.

> If Vivado warns that it cannot find `pred_top3.mem`, check it was added in
> step 3. A fallback: select `top` → *Settings → General → Generics/Parameters*
> → set `PREDICTOR_EN = 0`. Only the optional hardware prediction lookup is
> lost. Prediction in the software is not affected.

### 3.3 Add the constraints
**Add Sources → Add or create constraints → Add Files →
`constraints/nexys_a7_100t.xdc`**. Untick *Copy*, then **Finish**.

This file pins every port. The clock, reset, buttons, LEDs and 7-segment
display are unchanged from v1. The new ports are:

| Port | FPGA pin | Use |
|------|----------|-----|
| `UART_TXD_IN` | C4 | PC → FPGA (the USB-UART) |
| `UART_RXD_OUT` | D4 | FPGA → PC (the USB-UART) |
| `JA1` | C17 (`PULLUP true`) | External switch, Pmod JA pin 1 |

These pins were checked against Digilent's official
`Nexys-A7-100T-Master.xdc`. Do not edit them.

### 3.4 Synthesize, implement and check
1. **Run Synthesis**. When it finishes, open **Reports → Messages** and look
   for **critical warnings**. There should be none about unconnected ports
   or missing `.mem` files.
2. **Run Implementation**.
3. Open **Report Timing Summary**. **WNS must be ≥ 0** (no negative slack at
   10 ns / 100 MHz).
4. Open **Report Utilization** and note the LUT/FF/BRAM numbers for your report.
5. **Generate Bitstream**.

Record the results in Section 9. This is the first real synthesis of the
design, so it is a project result.

### 3.5 Program the board
1. **Open Hardware Manager → Open Target → Auto Connect**.
2. **Program Device** → select `top.bit` → **Program**.
3. The **DONE** LED on the board lights.

The design is lost when the board powers off. Program it again after each
power-up, or write it to the flash memory as described in the Vivado
documentation.

## 4. Check the board on its own (no laptop software yet)

Straight after programming, the FPGA is in **standalone mode**: the original
v1 design, driven by the 5 buttons. Run this check **before** connecting the
software:

| Do this | Expected result |
|---------|-----------------|
| Nothing (just programmed) | LEDs all off. The display reads state `0` (left) and ID `00` (right). The decimal point is **off** |
| Press **BTND** | Category changes, and the display ID becomes `06` |
| Press **BTNC** twice | LED 8:7 shows message view |
| Press **BTNC** again | **LED 9** lights (message confirmed) |
| Press **BTNR** | **LED 15** lights, and the display shows state `3`, ID `18` (emergency) |
| Press **BTNL** | Back to the main menu |
| Press **CPU RESET** | Everything returns to the reset state |

If this all works, the clock, reset, buttons, LEDs and display are correct.

## 5. Connect the external accessibility switch (optional)

If you have no external switch, skip this. The 5 board buttons are the main input anyway.

**Wiring:**

```
3.5 mm mono switch plug                 Nexys A7  Pmod JA (top row)
   TIP     ───────────────────────────►  JA pin 1   (FPGA C17)
   SLEEVE  ───────────────────────────►  JA GND pin
```

**Safety rules:**
- **Never** connect the switch or the jack to **VCC / 3.3 V**. The switch
  only shorts JA1 to GND. The FPGA's internal pull-up does the rest.
- Use the **mono** (tip + sleeve) contacts of the jack breakout.
- **Before wiring, look up which Pmod JA pins are GND and VCC** in the Nexys
  A7 reference manual for your revision. On standard 12-pin Pmods the
  pin-5/11 positions are GND and 6/12 are VCC, but always confirm this on
  your board.
- Wire with the board **powered off**.
- A 220 Ω resistor in series with the tip wire is cheap extra protection.

**Check in standalone mode:** if no laptop software is running yet, the first
press of the external switch starts the *legacy single-switch adapter* on the
original 24-message menu. The menu then scans by itself:

| Switch action | Effect |
|---------------|--------|
| Tap | Select |
| Hold 1–3 s, then release | Back |
| Hold 3 s | Emergency |

You should see the display ID step forward on its own, and react to your taps.

## 6. Find the board's COM port

With the board plugged in and powered on:

```powershell
cd d:\Projects\HDL-project\backend
python -m intellicomm_backend --list-ports
```

You will see the Nexys A7 as a **USB Serial Port** (FTDI), for example `COM7`.

- **COM3 and COM5 on your laptop are Bluetooth ports. Do not use them.**
- If you are unsure which one is the board, unplug it, run the command again,
  and see which port disappeared.
- You can also look in **Device Manager → Ports (COM & LPT)**.
- No port appears? Install or repair the FTDI driver. Vivado installs it, and
  it is also available from FTDI as "VCP drivers". Then try a different USB
  cable, because some cables are power-only.
- **Close** any serial terminal (PuTTY, Arduino Serial Monitor and so on).
  Only one program can open the COM port at a time. Vivado's Hardware Manager
  uses the JTAG channel and does **not** block the COM port.

## 7. Start the software in hardware mode

**Terminal 1: backend, on the real board** (use *your* port):
```powershell
cd d:\Projects\HDL-project\backend
python -m intellicomm_backend --port COM7
```
Do **not** pass `--simulate`.

**Terminal 2: frontend:**
```powershell
cd d:\Projects\HDL-project\frontend
npm run dev
```
Open **http://127.0.0.1:5173**.

## 8. Check the link

Check each line in order. Section 10 lists what to do if one fails.

| # | Where | Expected |
|---|-------|----------|
| 1 | Backend terminal | `mode=hardware` and the port opens with no error |
| 2 | Browser header | **Backend: connected**, **Mode: Hardware**, **FPGA: connected**, **Protocol: v3**. There is **no** yellow SIMULATION banner |
| 3 | Board 7-segment | The leftmost used digit shows the level with its **decimal point lit**. That dot means **host mode** (the laptop is in control). The right three digits show the cursor index |
| 4 | Board LEDs | **LED 14** on (host mode). **LED 13** blinks about once a second (laptop keep-alive). **LED 7:0** count up as the highlight moves |
| 5 | Browser | The Home board appears. With the default settings the highlight moves by itself only every **30 s**. **The FPGA is timing this.** The browser has no timer |
| 6 | Press **BTND** a few times, then **BTNU** | The highlight moves to the next and previous options immediately. The board's LEDs 7:0 change with it |
| 6b | Press **BTNC** | The highlighted row opens. Press **BTNC** again on an option to select it |
| 6c | Press **BTNL** | Goes back one level |
| 6d | *(If an external switch is fitted)* tap it | **LED 12** lights while it is pressed, and the tap selects |
| 7 | Hold 1–3 s, then release | Goes back one level |
| 8 | Hold 3 s | Red emergency screen and a spoken alert. **LED 15** latches on. Clear it on screen, and LED 15 goes off |
| 9 | Close the backend (Ctrl+C) | After ~5 s the board leaves host mode. The decimal point goes off and the original 5-button menu works again (Section 4). This is the safety fallback |
| 10 | Start the backend again | It reconnects, and the board returns to host mode |

**LED and display reference (host mode)**

| LED | Meaning |
|-----|---------|
| 7:0 | Cursor index (binary) |
| 8 | Level: 0 = choosing a group, 1 = choosing an item |
| 9 | Waiting for the next page from the laptop |
| 10 | Paused by the laptop |
| 11 | A valid page is loaded |
| 12 | External switch is down (JA1 only) |
| 13 | Toggles on each valid message from the laptop (blinks ~1 s) |
| 14 | Host mode |
| 15 | Emergency latched |

Onboard buttons in host mode:

| Button | Function |
|--------|----------|
| **BTND** | Next option |
| **BTNU** | Previous option |
| **BTNC** | Select |
| **BTNL** | Back |
| **BTNR** | Emergency |
| **CPU RESET** | Resets the FPGA. The laptop then sends the page again |

## 9. Bring-up record

Fill this in. It is evidence for your report that the hardware was really
tested.

| Check | Result (pass/fail, values) | Date / tester |
|-------|----------------------------|---------------|
| Synthesis: critical warnings | | |
| Timing: WNS at 100 MHz | | |
| Utilization: LUT / FF / BRAM | | |
| Section 4 standalone checks | | |
| Section 5 external switch | | |
| Section 8 checks 1–10 | | |
| Scan period measured with a stopwatch (10 steps ÷ 10) vs setting | | |
| Time from switch press to speech (rough) | | |

## 10. Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Vivado: `pred_top3.mem` not found | Not added as a source | Add `rtl/mem/pred_top3.mem` (Section 3.2), or set `PREDICTOR_EN = 0` |
| Timing fails (negative WNS) | Unexpected for this design | Save the timing report and see which path fails |
| No COM port | Driver or cable | Section 6 |
| Backend: "could not open port" / access denied | Another program has the port | Close serial monitors, unplug and replug the board, and try again |
| Browser says **FPGA: disconnected**, LED 13 not blinking | Wrong COM port, board not programmed, or UART not working | Check the DONE LED, check the port, program again |
| Backend reports `protocol_mismatch` | An old bitstream (v1 or v2) is on the board | Rebuild and program from the current `rtl/` |
| Display decimal point never lights | The board is not getting the laptop's pages | Check the port, and the backend log for errors |
| Buttons work but the external switch does nothing | Wrong switch wiring | Re-check the tip→JA1 and sleeve→GND wiring |
| Board buttons do nothing in host mode | The board is waiting for a page (LED 9 on), or it is paused (LED 10 on) | Wait a moment. If it stays like this, restart the backend. BTNR emergency always works |
| Switch seems "always pressed" (LED 12 stuck on) | JA1 shorted to GND, or the jack wiring is reversed | Check the wiring. The input is active-low with a pull-up |
| Speech silent | Speech is off, or the Windows volume is down | Caregiver → Settings → Voice, then **Test voice**. Check that the backend was not started with `--no-speech` |
| Screen shows a **SIMULATION** banner | The backend was started with `--simulate` | Restart it with `--port COMx` |
