# FPGA Assistive Communication Device (IntelliComm 2.0)

An assistive communication aid for the Digilent Nexys A7-100T
(`xc7a100tcsg324-1`). The FPGA is written in Verilog with no vendor IP. A Python
backend and a React UI sit on top of it.

The original design is a 5-button menu of 24 fixed messages. It is kept as the
board's **standalone mode** and still works with no laptop attached. IntelliComm
2.0 adds a **host mode**: the laptop describes pages over UART, the FPGA scans
them, and the user builds sentences word by word with suggestions and speech.

| Mode | What runs | Input |
|------|-----------|-------|
| Standalone | `comm_fsm` + `message_mem` on the board. Shows IDs on the LEDs and 7-segment display, text on VGA, and speaks through the audio jack | 5 board buttons (optionally one external switch on JA1) |
| Host | `scan_engine` on the board, vocabulary / sentences / prediction / speech on the laptop | Board buttons and/or one external switch |

If the laptop stops talking for 5 s, the board falls back to standalone mode.

## Requirements

| Tool | Used for |
|------|----------|
| [Icarus Verilog](https://steveicarus.github.io/iverilog/) (`iverilog`, `vvp`) | FPGA simulation |
| [GTKWave](https://gtkwave.sourceforge.net/) | Viewing `.vcd` waveforms (optional) |
| Xilinx Vivado | Synthesis, implementation, bitstream and programming |
| Python 3.10 or newer | Backend, ML scripts, simulation runner |
| Node.js and npm | React frontend |
| Digilent Nexys A7-100T board + micro-USB cable | Running on hardware. The one cable carries power, programming and the UART link |
| *Optional:* VGA monitor, speaker, 3.5 mm accessibility switch | VGA text display, audio from the board, external switch on Pmod JA1 |

Python packages are listed in `backend/requirements.txt` (`pyserial`,
`websockets`, `pyttsx3`, `pytest`). Frontend packages are in
`frontend/package.json`.

## Folder guide

| Path | Contents |
|------|----------|
| `rtl/` | Synthesizable Verilog. Standalone mode: `top`, `debouncer`, `comm_fsm`, `message_mem`. Host mode: `switch_input`, `scan_engine`, `tick_gen`, `uart_rx/tx`, `frame_rx/tx`, `cmd_decoder`, `event_encoder`, `sync_fifo`, `predictor_rom`. Output: `vga_sync`, `vga_text`, `font_rom`, `voice_player`, `voice_table` |
| `rtl/mem/` | Memory files loaded with `$readmemh`: `pred_top3.mem` (word prediction) and `voice.mem` (spoken clips) |
| `sim/` | Self-checking testbenches and `run_all.py`, which lints the RTL and runs them all |
| `constraints/` | Nexys A7-100T XDC pin constraints |
| `backend/` | Python backend (`intellicomm_backend`): serial link, mock FPGA, vocabulary, sentences, prediction, speech, WebSocket server |
| `frontend/` | React + TypeScript UI: communication view and caregiver view |
| `ml/` | Synthetic data, n-gram model training and evaluation, FPGA prediction table export |
| `shared/` | Shared data: vocabulary, sample profile, legacy message catalogue, trained model files |
| `tools/` | `validate_vocabulary.py`, `make_voice.py`, `board_mirror.py` |
| `docs/` | Documentation (see below) |

### Documentation

| Document | Topic |
|----------|-------|
| [intellicomm-architecture.md](docs/intellicomm-architecture.md) | System architecture and design decisions. Start here |
| [architecture.md](docs/architecture.md) | The original 5-button design (standalone mode) |
| [protocol-uart.md](docs/protocol-uart.md) | UART protocol between the FPGA and the backend |
| [contracts-events.md](docs/contracts-events.md) | WebSocket events between the backend and the UI |
| [vocabulary-model.md](docs/vocabulary-model.md) | Vocabulary data model and predictor API |
| [fpga-design.md](docs/fpga-design.md) | FPGA modules and status |
| [fpga-board-setup.md](docs/fpga-board-setup.md) | Vivado build and hardware bring-up guide |
| [backend.md](docs/backend.md), [frontend.md](docs/frontend.md) | Backend and UI details |
| [ml-evaluation.md](docs/ml-evaluation.md) | Prediction model and evaluation |
| [user-settings-and-demo.md](docs/user-settings-and-demo.md) | User settings and the demonstration |

## Controls

### Board buttons

| Button | Standalone mode | Host mode |
|--------|-----------------|-----------|
| BTNU | Previous | Previous option |
| BTND | Next | Next option |
| BTNC | Select / confirm | Select (same as a short press of the switch) |
| BTNL | Back | Back (same as a long press of the switch) |
| BTNR | Emergency | Emergency |
| CPU RESET | Reset | Reset. The laptop then sends the page again |

In host mode the board buttons are the main input. Auto-advance of the
highlight is optional and slow by default (30 s).

### External switch (optional, Pmod JA1)

The input is active low: the switch shorts JA1 to GND. Never connect it to
VCC. See [fpga-board-setup.md](docs/fpga-board-setup.md) for wiring.

| Action | Effect |
|--------|--------|
| Short press | Select |
| Hold 1-3 s, then release | Back |
| Hold 3 s | Emergency (fires without release) |
| Tap under 100 ms | Ignored (tremor rejection) |

## Message list

`msg_id = category * 6 + position`. This is the standalone-mode menu. The text
is stored in `rtl/message_mem.v`.

| Position | BASIC (0-5) | NEEDS (6-11) | HEALTH (12-17) | EMERGENCY (18-23) |
|----------|-------------|--------------|----------------|-------------------|
| 0        | 0 YES       | 6 WATER      | 12 MEDICINE    | 18 I NEED HELP    |
| 1        | 1 NO        | 7 FOOD       | 13 PAIN        | 19 HELP           |
| 2        | 2 THANK YOU | 8 TOILET     | 14 SEVERE PAIN | 20 CALL FAMILY    |
| 3        | 3 PLEASE    | 9 REST       | 15 CALL DOCTOR | 21 CANNOT BREATHE |
| 4        | 4 WAIT      | 10 TOO HOT   | 16 I FEEL SICK | 22 CHEST PAIN     |
| 5        | 5 HELLO     | 11 TOO COLD  | 17 I FEEL DIZZY | 23 I HAVE FALLEN |

In host mode the vocabulary lives on the laptop (`shared/vocabulary/`) and is
editable from the caregiver view.

## Local simulation (Icarus Verilog)

Run every FPGA testbench from the project root:

```sh
python sim/run_all.py
```

It lints all of `rtl/*.v` with `iverilog -g2001 -Wall`, then runs each
testbench and requires a `TEST PASSED (N checks)` line from it. Outputs go to
`sim/out/` (git-ignored). The testbenches are `tb_comm_fsm`, `tb_switch_input`,
`tb_scan_engine`, `tb_uart`, `tb_top_host` and `tb_voice`. `sim/` also holds
`tb_vga_sync.v`, which `run_all.py` does not run.

To run only the original menu testbench:

```sh
iverilog -g2001 -Wall -o tb_comm_fsm.vvp rtl/comm_fsm.v rtl/message_mem.v sim/tb_comm_fsm.v
vvp tb_comm_fsm.vvp
```

Waveforms are written as `.vcd` files (open with GTKWave). `debouncer` has no
testbench of its own.

## Running the software

### Backend

```sh
cd backend
pip install -r requirements.txt
python -m intellicomm_backend --simulate        # no board: software copy of the scan engine
python -m intellicomm_backend --list-ports      # find the board's COM port
python -m intellicomm_backend --port COM7       # real board (use your port)
```

Useful options: `--no-speech` (log instead of speaking), `--profile <id>`,
`--ws-port <n>` (default 8765). The UI talks to `ws://127.0.0.1:8765`.

### Frontend

```sh
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. Other scripts: `npm test`, `npm run typecheck`,
`npm run build`.

### Tests and data

```sh
cd backend && python -m pytest        # backend tests
cd ml && python -m pytest             # ML tests
python ml/run_all.py                  # regenerate the model from synthetic data
python tools/validate_vocabulary.py   # check the vocabulary files
```

All ML data is synthetic. No real user data is included.

## Vivado lab build

The full step-by-step guide, with checks at each stage, is
[docs/fpga-board-setup.md](docs/fpga-board-setup.md). In short:

1. **Create Project** > RTL Project, part `xc7a100tcsg324-1`.
2. **Add Design Sources:** every `.v` file in `rtl/`, plus the memory files
   `rtl/mem/pred_top3.mem` and `rtl/mem/voice.mem`.
3. **Add Simulation Sources:** the testbenches you want from `sim/`.
4. **Add Constraints:** `constraints/nexys_a7_100t.xdc`.
5. In each "Add" dialog, **untick "Copy sources into project"**. Vivado project
   folders are git-ignored, so edits to copied files would not be tracked.
6. Set `top` as the design top.
7. Run **Behavioral Simulation** if you want, then **Run Synthesis** >
   **Run Implementation** > **Generate Bitstream**.
8. Check the timing summary (WNS must be 0 or more) and the DRC reports.
9. **Open Hardware Manager** > Open Target > Auto Connect > **Program Device**.

> Verify the pin assignments against the board schematic before programming.

Per `docs/fpga-design.md`, the design has passed simulation but has **not yet
been synthesized in Vivado, timing-checked or run on a board**. If the memory
files are not found, check they were added as sources.

## Hardware check list

### Standalone mode (just programmed, no laptop software)

- After reset, `LED[15:0]` is all off and the display reads state `0`, ID `00`.
- BTND in the main menu steps the category on `LED[6:5]`; the ID reads `06`.
- BTNC twice reaches the message view (`LED[8:7]` = `10`).
- A third BTNC confirms the message (`LED[9]` on).
- BTNR lights `LED[15]` from any state; the display reads state `3`, ID `18`.
- BTNL leaves emergency and returns to the main menu.

### Host mode (backend running with `--port`)

- The browser header shows Backend connected, Mode Hardware, FPGA connected.
  There is no yellow SIMULATION banner.
- The 7-segment display shows the level with its decimal point lit. The other
  digits show the cursor index.
- `LED[14]` is on (host mode) and `LED[13]` blinks about once a second.
  `LED[7:0]` show the cursor index.
- BTND / BTNU move the highlight, BTNC selects, BTNL goes back.
- BTNR gives the red emergency screen and a spoken alert, and `LED[15]` latches on.
- Stop the backend (Ctrl+C). After about 5 s the decimal point goes off and the
  standalone menu works again.

The full table of LEDs, checks and troubleshooting is in
[docs/fpga-board-setup.md](docs/fpga-board-setup.md).

## Safety note

This is a course prototype. It is not a certified medical or emergency-alert
device and must not be relied on to summon help. It only expresses what the user
selects and makes no diagnosis or treatment suggestion. Personal data stays on
the local machine under `data/` (git-ignored), and learning from history needs
explicit consent.
