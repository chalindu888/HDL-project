# IntelliComm 2.0: System Architecture

IntelliComm is a single-switch **Augmentative and Alternative Communication
(AAC)** system. A person who can reliably make *one* movement presses one
accessibility switch. The system scans the options automatically, and the
person can then:

- express needs, feelings, opinions and questions
- take part in conversation
- build **original sentences word by word**, with word suggestions
- have the laptop speak what they wrote

Board: Digilent Nexys A7-100T (`xc7a100tcsg324-1`, 100 MHz). Owner of this
document and of all shared contracts: **Agent 1 (lead architect)**.

| Contract | File |
|----------|------|
| UART protocol v2 (FPGA ⇄ backend) | [protocol-uart.md](protocol-uart.md) |
| WebSocket event contract v2 (backend ⇄ UI) | [contracts-events.md](contracts-events.md) |
| Vocabulary data model and predictor API | [vocabulary-model.md](vocabulary-model.md) |
| Shared datasets | `shared/vocabulary/`, `shared/profiles/sample/`, `shared/catalogue/` |

---

## 1. Starting point (audit of commit `01da993`)

The original design was a 5-button menu selector of 24 fixed messages:
`debouncer`, `comm_fsm`, `message_mem` and `top`. Its testbench passes 59
checks. The code is clean and is **kept unchanged**. In 2.0 it becomes the
FPGA's **standalone mode**, which still works with no laptop attached.

The original design has three gaps for the target users:

1. It needs five buttons and fine motor control.
2. It is a closed list of 24 messages, with no way to express original thoughts.
3. It has no link to a screen or to speech.

## 2. Key architectural decision: the FPGA as a generic scan engine

The vocabulary is open and user-editable: hundreds of words, personal names
and saved phrases. It cannot live in FPGA ROM. The FPGA still has to remain
the **source of truth for physical interaction and scanning**. So the
responsibilities are split like this:

| Layer | Owns | Does not own |
|-------|------|--------------|
| **FPGA** | Switch sync/debounce, press classification (short / long / very long / rejected), all scan timing (period, first-item dwell, loops), group→item scanning, selection, in-page back, emergency detection, idle detection, page tokens, UART, standalone fallback, optional prediction lookup | What the items *mean* |
| **Python backend** | Vocabulary, page composition (what each item is), sentence state and undo, grammar display, prediction, history, profiles, speech | The cursor (it never moves it in hardware mode) |
| **React UI** | Rendering pages, cursor, sentence, suggestions; caregiver tools | Any timer that advances scanning |

The backend describes each page to the FPGA. A page is *N items in G groups*,
sent as `SET_GROUP` and then `SET_PAGE` with a token. The FPGA scans it and
reports `CURSOR`, `SELECT(token, index)`, `BACK`, `EMERGENCY` and `IDLE`.
Events carrying an old token are dropped, so a slow laptop can never cause
the wrong item to be selected.

**Simulation mode** replaces the FPGA with `mock_fpga.py`, a software copy of
the same scan engine. It talks **the same 6-byte frames**, so there is still
exactly one scan controller. The UI labels simulation clearly.

## 3. System diagram

```
 3.5 mm switch ─JA1(C17)─┐                 Nexys A7-100T
 BTNC (switch) ──────────┼─► switch_input ─► scan_engine ◄── cmd_decoder ◄── frame_rx ◄── uart_rx ◄─ C4
 BTNL/BTNR (back/emerg) ─┘   (press class)   (groups/items,       │                               (UART_TXD_IN)
                                              dwell, tokens)      ├─► predictor_rom (optional)
 BTNU/D/C/L/R ─► debouncer ×5 ─► comm_fsm ─► message_mem          │
                 (standalone mode, original design, unchanged)    ▼
                                         event_encoder ─► frame_tx ─► uart_tx ──────────────────► D4
                                         LEDs / 7-segment                                 (UART_RXD_OUT)
                                                │ USB-UART 115200 8N1
 ┌──────────────────────────────────────────────▼──────────────────────────────────────────────┐
 │ Python backend   serial_link | mock_fpga ─► protocol ─► controller ─► pages / sentence /    │
 │                  prediction (ml/intellicomm_ml) / speech (pyttsx3) / storage (data/profiles) │
 └──────────────────────────────────────────────┬──────────────────────────────────────────────┘
                                                │ ws://127.0.0.1:8765  JSON v2
 ┌──────────────────────────────────────────────▼──────────────────────────────────────────────┐
 │ React UI   communication view (page renderer, sentence bar, suggestions, emergency)        │
 │            caregiver view (vocabulary, phrases, history, settings, profiles, status)       │
 └─────────────────────────────────────────────────────────────────────────────────────────────┘
 Offline: ml/ generate_dataset → train → evaluate → shared/model/*.json, rtl/mem/pred_top3.mem
```

## 4. Interaction design

| User action | Effect |
|-------------|--------|
| Wait | The highlight moves on (default 1.5 s). The first item stays longer (default 2.25 s) |
| Short press | Select the highlighted group or item |
| Long press, then release (1–3 s) | Back: out of the group, or up to the parent page |
| Hold for 3 s | Emergency, from anywhere. Fires without release |
| Quick tap under 100 ms | Ignored (tremor rejection) |

All of these timings are per-user settings. Scanning is in two levels:
first the user picks a group, then an item inside it. Groups hold 6 items or
fewer. This keeps the number of scan steps low on pages that have many words.
Every sub-page also has an explicit **Back** item, for users who find a long
press hard.

**Communication domains:** needs, feelings, social conversation, questions,
learning, interests, health and comfort (with body parts and severity), and
emergency. Each domain has ready-made phrases. The core feature is the
**sentence builder**:

- a suggestions group comes first
- then actions: Speak, Undo, Delete word, Clear, Save phrase, Home
- then 14 word groups: pronouns, doing words (verbs), feelings, describing words, little
  words and connectors, question words, time, people (with personal names),
  things, places, interests, body, health, and adverbs

## 5. Intelligence

- A trigram n-gram model with stupid backoff, compared against bigram and
  frequency baselines. It is trained **only on synthetic data**, which is
  labelled as synthetic.
- The UI shows the top 4 word suggestions and up to 2 phrase completions. They
  are never inserted or spoken automatically.
- Personal adaptation (user counts) happens **only with explicit consent**
  (`consent.learn_from_history`, off by default).
- Optional FPGA lookup: a 64-word bigram top-3 table loaded with
  `$readmemh`. It is cross-checked against the software model. Any
  performance claim needs a measurement.

## 6. Repository layout

```
rtl/ sim/ constraints/      FPGA (Agent 3)        rtl/mem/pred_top3.mem generated by ml/
ml/                         NLP / ML (Agent 4)    shared/model/ generated outputs
backend/                    Python backend (Agent 5)
frontend/                   React UI (Agent 2)
shared/                     Contracts data (Agent 1): vocabulary, profiles, legacy catalogue
tools/                      validate_vocabulary.py and repo-wide scripts
docs/                       Contracts (Agent 1) + per-component docs + test report (Agent 6)
data/                       Runtime profile storage (git-ignored)
```

## 7. Agent organisation and milestones

| Agent | Role | Owns |
|-------|------|------|
| 1 | Lead architect and integration | `shared/`, contracts in `docs/`, `tools/`, integration decisions |
| 2 | React frontend and accessibility | `frontend/`, `docs/frontend.md` |
| 3 | FPGA and Verilog | `rtl/`, `sim/`, `constraints/`, `docs/fpga-design.md` |
| 4 | NLP and ML | `ml/`, `shared/model/`, `rtl/mem/pred_top3.mem`, `docs/ml-evaluation.md` |
| 5 | Python backend and data | `backend/`, `docs/backend.md` |
| 6 | Testing, validation and documentation | integration tests, `docs/test-report.md`, demo guide, README |

Agents 2–5 build against the frozen contracts at the same time. Only Agent 1
changes contracts. Agent 6 runs after integration.

The milestones follow the brief:

1. Hardware scanning
2. Vocabulary and sentence builder
3. Prediction
4. UART and live integration
5. Personalisation
6. Testing and demonstration

The current status of each feature is recorded in `docs/test-report.md`,
separated into *unit tested*, *simulated*, *software-integrated* and
*physically verified*.

## 8. Safety and ethics

- This is a student prototype. It is **not** a certified medical device or
  emergency alarm.
- The system expresses only what the user selects. It makes no diagnosis or
  treatment suggestion, and infers no emotion or condition.
- The device still works if the laptop fails: the FPGA falls back to
  standalone mode after 5 s without the host. The UI shows a banner when the
  FPGA is disconnected.
- All personal data stays on the local machine under `data/` (git-ignored).
  Learning from history needs consent.
