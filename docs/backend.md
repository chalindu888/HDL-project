# IntelliComm 2.0 Python backend

The backend implements UART protocol **v3**. The board buttons are the main input. Auto-advance is slow and optional. Prediction is a supporting feature that can be turned off.

Owner: Agent 5. Code: `backend/intellicomm_backend/`. Tests: `backend/tests/`.

The backend sits between the FPGA scan engine and the React UI:

```
Nexys A7 (scan engine) ⇄ USB-UART 6-byte frames ⇄ backend ⇄ WebSocket JSON ⇄ React UI
                         (or mock_fpga.py in simulation)
```

The normative contracts are `docs/protocol-uart.md`, `docs/contracts-events.md`
and `docs/vocabulary-model.md`. This file explains how the backend implements them.

## 1. Running

Install the dependencies once (Python 3.10+; developed on 3.14):

```
pip install -r backend/requirements.txt
```

Run it **from the `backend/` folder**. Paths to `shared/`, `ml/` and `data/` are
worked out from the package location, so the current folder does not affect them.

```
cd backend
python -m intellicomm_backend --simulate                 # no hardware, mock FPGA
python -m intellicomm_backend --port COM5                # real board
python -m intellicomm_backend --list-ports               # find the board's COM port
```

You can also run `pip install -e backend` once. After that
`python -m intellicomm_backend ...` (or the `intellicomm-backend` script) works from any folder.

| Flag | Default | Meaning |
|------|---------|---------|
| `--simulate` / `--port P` / `--list-ports` | one is required | Mode |
| `--ws-port N` | 8765 | WebSocket port (always bound to 127.0.0.1) |
| `--profile ID` | `sample` | Profile to load (`shared/profiles/ID` or `data/profiles/ID`) |
| `--data-dir DIR` | `<repo>/data` | Runtime data folder (git-ignored) |
| `--no-speech` | off | Log the speech text instead of speaking it |
| `--log-level L` | INFO | DEBUG shows every UART frame |

In simulation the UI has three inputs. All three are rejected in hardware mode with `not_in_simulation`, where the real buttons and switch go straight to the FPGA.

- `sim_button` (`up`/`down`/`select`/`back`/`emergency`) presses a simulated Nexys A7 board button: BTNU, BTND, BTNC, BTNL or BTNR.
- `sim_switch` (down/up) drives the external single switch on JA1.
- `sim_select` clicks a tile directly.

## 2. Architecture

| Module | Role |
|--------|------|
| `protocol.py` | Frame encode/decode, checksum, a dataclass for every frame type in both directions, and a streaming `FrameParser` that resyncs on the next `0xA5` |
| `mock_fpga.py` | A software copy of protocol v3 §3, §3.1 and §3.2 (board buttons). It was checked line by line against `rtl/scan_engine.v`, `rtl/switch_input.v` and `rtl/cmd_decoder.v`. It speaks real 6-byte frames. Time is injected with `advance(ms)` (10 ms ticks), so tests are deterministic |
| `link.py` | The `Link` interface and `SimLink` (an in-memory link to the mock; bytes go through the real parser) |
| `serial_link.py` | pyserial on a reader thread. Reconnects every 2 s. Frames are posted to the asyncio loop |
| `storage.py` | Atomic JSON writes, JSONL history, profile folders, copy-on-first-use |
| `vocabulary.py` | Built-in and profile data, caregiver CRUD, tokenizer, history, user model |
| `sentence.py` | The token list and its undo stack |
| `grammar.py` | `display_text` rules (contract §6 only) |
| `pages.py` | Composes the standard pages (contract §5) |
| `prediction.py` | Wraps `intellicomm_ml.predictor.NgramPredictor`, with a built-in fallback ranker |
| `speech.py` | pyttsx3 on a worker thread, or log-only |
| `settings.py` | Validates settings and converts them to `SET_SCAN`/`SET_PRESS` |
| `controller.py` | The application state machine |
| `ws_server.py` | WebSocket server: snapshot, broadcast, commands and acks |
| `__main__.py` | The CLI |

**Threads.** The controller, the mock FPGA, the WebSocket server and all storage
writes run on one asyncio thread, so their state needs no locks. Two other threads exist:

- The serial reader thread. It only parses bytes and posts frames with
  `call_soon_threadsafe`.
- The speech worker thread. It owns the pyttsx3 engine.

**One scan controller.** In hardware mode the FPGA scans. In simulation
`mock_fpga.py` scans. The backend never moves the cursor. It only sends pages
(`SET_GROUP`… + `SET_PAGE`) and settings (`SET_SCAN`, `SET_PRESS`).

**Re-entrancy.** `SimLink.send()` only feeds bytes to the mock. The mock's
replies are delivered by `SimLink.pump()`, which runs on a 10 ms timer, after
each WebSocket command, and explicitly in tests. Because of this the
controller is never re-entered in the middle of an action.

## 3. How a SELECT becomes an action

1. The frame arrives (`SELECT token index`). If `token` is not the current page token, the frame is dropped and logged (`stale_dropped`). The same check applies to `BACK`, `CURSOR` and `IDLE`.
2. The item at `index` on the current page is looked up. If the index is invalid, the backend logs it and re-sends the page.
3. The action depends on the item kind:

   | Kind | Action |
   |------|--------|
   | `word` / `prediction` | Append the word. On `words:*` with `return_to_builder_after_word`, go to `builder` |
   | `phrase_prediction` | Append the phrase's remaining tokens as one undo step |
   | `category` | Open `phrases:<cat>` |
   | `word_group` | Open `words:<wg>` |
   | `phrase` | On `emergency`, speak at once. Otherwise go to `confirm` (or speak directly if `confirm_before_speak` is false) |
   | `action` (`act.*`) | Speak, undo, delete, clear, save, open a page, confirm, clear emergency… |
4. A new page with a new token (mod 256) is **always** sent afterwards, even when the page is the same one, so the FPGA leaves WAIT_PAGE.

Navigation: each page has an explicit `parent`.

| Page | Parent |
|------|--------|
| `phrases:*`, `saved`, `history` | `home` |
| `builder` | `home` |
| `words:*` | `builder` |
| `confirm` | The page it was opened from |
| `emergency` | The page before the emergency |

- `BACK` goes to the parent. On `home` it re-sends `home`.
- `IDLE` goes to the parent, except on `home`, `builder` and `emergency`.

Emergency:

- `EMERGENCY(1)` (switch or BTNR) does four things: it sets `emergency_active`, emits `emergency{active:true}`, speaks `p.i_need_help_now` **once** if `settings.emergency.hold_speaks` is set, and opens the `emergency` page.
- `act.emergency_clear` and the `emergency_clear` command send `EMERGENCY_CLEAR` and emit `emergency{active:false, source:"cleared"}`.

Page composition:

- Groups hold at most 6 items.
- A page has at most 16 groups and 255 items. If a list needs more than the remaining groups (`wg.verbs` has 92 words), the group size grows so that it still fits in 16 groups.
- Hidden items and categories are skipped.
- `category_order` and `word_group_order` are respected.
- Personal words come first in their word group.

## 4. Speech

- Speech happens only on `act.speak`, `act.confirm_speak`, an emergency-page phrase, the emergency hold, `LEGACY_SPEAK` or `speak_test`.
- Each of these calls `speech.speak()` exactly once.
- The pyttsx3 engine is created and used only on its worker thread, one utterance at a time, through a queue, so it is never re-entered.
- A failed utterance is logged and **not retried**, because a retry could make the device speak twice. The engine is rebuilt for the next utterance.
- The backend falls back to log-only speech (`status.speech_available=false`) when any of these is true: `--no-speech` is set, pyttsx3 is missing, or the engine fails to initialise.
- If `settings.voice.enabled` is false, the `spoken` event is still sent but no audio plays.
- A sentence is spoken as its `display_text`, which adds capitalisation and the final `.` or `?`.
- After speaking, the sentence is kept. The user can Clear it, and the Clear can be undone.

Consent:

- A history entry is written only if `consent.store_history` is on. This covers every source except `test`.
- The personal user model is updated, and passed to the predictor, only if `consent.learn_from_history` is on.

## 5. Storage layout

```
data/profiles/<id>/profile.json        settings, consent, orders, hidden_items, custom_categories,
                                       item_overrides (edits to built-in items)
data/profiles/<id>/personal.json       personal words (u.*)
data/profiles/<id>/saved_phrases.json  saved and caregiver phrases (s.*)
data/profiles/<id>/history.jsonl       one JSON line per spoken entry (h.<n>)
data/profiles/<id>/user_model.json     only created when learning is allowed
```

- `shared/profiles/<id>/` is copied on first use and never written.
- All JSON files are written atomically: a temp file is written, fsynced, then moved into place with `os.replace`.
- IDs never change.
  - New words: `u.<slug>`, made unique with `_2`, `_3`…
  - Categories: `ucat.<slug>`.
  - Saved phrases: `s.<slug>`.
- Built-in items cannot be deleted, only hidden.
- `profile_create` copies settings and vocabulary but never history or the user model.
- A blank new profile starts with both consents off.

## 6. Error handling

- **Bad UART frames.** The parser drops them and resyncs. The backend counts them and logs each one. It sends an `error{code:"bad_frame"}` event at most once every 5 s.
- **Serial loss.** The backend sends `error{code:"serial_lost"}` and `status.fpga_connected=false`, then tries to reconnect every 2 s. On reconnect it re-sends the settings and the current page.
- **Heartbeat timeout (3 s).** `fpga_connected` becomes false.
- **Host mode dropped.** If a heartbeat shows the FPGA is not in host mode, the backend re-sends the settings and the page.
- **Protocol mismatch.** If `HEARTBEAT.B1 ≠ 3`, the backend sends `error{code:"protocol_mismatch"}` and stops sending everything except `PING` until a v3 heartbeat arrives.
- **FPGA `ACK` with an error status.** The backend sends `error{code:"fpga_rejected"}`.
- **Bad WebSocket input.** Invalid JSON, a wrong envelope, an unknown command or invalid arguments all get `ack{ok:false, error}`. The server keeps running.
- **Settings updates.** They are validated against the protocol ranges. Milliseconds are rounded **down** to protocol units, so 2250 ms of dwell becomes 22, which is 2.2 s.

**How settings reach the FPGA (v3).** The backend sends `SET_SCAN`, `SET_DWELL` and `SET_PRESS` at startup, on every reconnect, and whenever the scanning settings change.

| Setting | Range | Frame |
|---------|-------|-------|
| `scan_period_ms` | 500–30000 | `SET_SCAN` 16-bit period; **0 when `auto_advance` is false**. The stored period is still validated so auto-advance can be switched back on |
| `first_item_dwell_ms` | 500–45000 | `SET_DWELL` 16-bit, 5–450 |
| `max_loops` | 1–9 | `SET_SCAN` B3 |
| Press timings | unchanged | `SET_PRESS` |

When `selection.show_suggestions` is false:

- The builder has no Suggestions group.
- Word pages have no suggestion items.
- The `suggestions` event has empty lists (`model` is still sent).

Profile copies made before v3 have no `auto_advance` or `show_suggestions`. Missing keys are filled from the v3 defaults when the profile loads (`auto_advance: true`, `show_suggestions: true`, 30 s / 30 s). Values that already exist are kept.

## 7. Tests

From the repository root:

```
python -m pytest backend/tests -q
```

The tests need no hardware, no speech engine and no prediction model. They use a
fake speech engine and a fake predictor. The suite covers:

- **Protocol.** The worked example from protocol §6, byte-exact; every frame type round-tripped; checksum; and resync after junk, bad checksums and unknown types.
- **Mock scan engine.** Flat and grouped pages, 1-item groups, dwell, wrap, long press at both levels, very long press (fires before release), rejected presses, `max_loops` (ITEM→GROUP, and IDLE sent once), WAIT_PAGE with the new-page exit and the 3 s fallback, bad `SET_PAGE`, range checks, PAUSE, `EMERGENCY_CLEAR`, heartbeat and host timeout.
- **Pages.** The limits on every standard page, hiding, ordering, and personal words first.
- **Sentence and grammar.** Undo for each operation; grammar rules that keep the meaning, checked exhaustively over small token sets.
- **Vocabulary.** CRUD persisting across a reload, validation, tokenizer, history consent, profile create and copy.
- **Protocol v3.** The `SET_SCAN` example `A5 84 01 2C 03 AA` byte-exact, `SET_DWELL`, period 0.
- **Mock v3 (§3.2).** Reset defaults 300/300; heartbeat period saturated at 255 (0 when auto-advance is off); period 0 means no auto-advance and no IDLE; BTNU/BTND step with wrap at both levels and restart the step timer; button presses reset the loops and re-arm IDLE; BTNC acts as a short press and BTNL as a long press, both source 1; buttons are ignored in WAIT_PAGE and PAUSE but BTNR still works; buttons send no SWITCH frames and do not set the switch flag; the external switch keeps working alongside the buttons.
- **Controller v3.** "I want to talk about my idea" is built using **only `sim_button` presses with auto-advance off**, and exactly one speech call is checked. Also tested: BTNL and BTNR, `sim_button` validation and its rejection in hardware, toggling `auto_advance` (sends `SET_SCAN` 0), the v3 frames the hardware receives, scanning ranges, `show_suggestions`, and old profile copies.
- **Controller end-to-end (switch).** "I want to talk about my idea" is built from scheduled switch presses with an injected clock, and exactly one speech call is checked. Also tested: the emergency flow, consent gating, stale tokens, BACK and IDLE, confirm, LEGACY_SPEAK, rejection of sim commands in hardware mode, protocol mismatch, and serial loss.
- **WebSocket.** A real server on a random port with a real client: snapshot order, commands, acks and error cases.
- **Serial link.** A fake port: split reads, resync, and reconnect after an `OSError`.

## 8. Status

**Tested:**

- Everything in §7 (automated).
- A manual smoke test: `--simulate --no-speech` with a WebSocket client.
- Prediction with Agent 4's `NgramPredictor` and `shared/model/ngram_model.json`. Those files were present when this was written. The backend falls back to its own ranker if they are missing.

**Not tested:**

- The real serial path against a Nexys A7. It has only been run against a fake serial object.
- Real pyttsx3 audio output, because the tests use a fake.
- `PREDICT_QUERY` comparison with the FPGA table. It is not implemented; `PREDICT_RESULT` frames are only logged.

**How the mock matches the RTL (protocol §3.1):**

- Press length is counted in 10 ms ticks. The thresholds use `>=`. `long_reached` fires when the hold equals the long threshold exactly.
- SWITCH frames are sent for every press, in every state and mode.
- A very long press raises EMERGENCY in WAIT_PAGE and during PAUSE, but only in host mode. Apart from that, a press that starts in WAIT_PAGE, while paused, with no page, or outside host mode has no effect.
- A pass is "level length" scan steps since the last reset. Any non-ignored switch-down, even one that ends up rejected, resets the pass count and re-arms IDLE. So does a new page or a level change.
- `max_loops` at item level returns to the group being scanned.
- The 3 s WAIT_PAGE fallback re-commits from the top level: cursor 0, dwell, and a CURSOR frame. It does not re-arm IDLE.
- Staged groups are cleared only by a successful `SET_PAGE`.
- Only a valid `SET_PAGE` or `SET_MODE(1)` enters host mode. Leaving host mode, by timeout or `SET_MODE(0)`, drops the page and clears PAUSE.
- `PREDICT_QUERY` answers from `rtl/mem/pred_top3.mem`. With no table (`PREDICTOR_EN=0`) it returns ACK status 2.
- **v3 board buttons** act once, on the press edge.
  - BTND/BTNU move the cursor by +1/−1 at the current level, with wrap, and restart the step timer.
  - BTNC is a short press and BTNL a long press, both with source 1.
  - BTNR raises EMERGENCY(1, source 1) and works in WAIT_PAGE and PAUSE.
  - The other buttons are ignored in WAIT_PAGE, while paused, with no page, or outside host mode.
  - An accepted button press resets the `max_loops` count and re-arms IDLE.
- **v3 auto-advance.** A scan period of 0 turns it off, so `max_loops` and IDLE never fire.
- The step timer freezes while the switch is held or the engine is paused.
- A press still held when a new page commits is ignored on release.
- The first-item dwell applies at the first position of every level.

**Mock limits:**

- The mock does not emulate the standalone `comm_fsm` menu or the legacy single-switch adapter.
- It does not model the debouncer's latency or the event FIFO. Frames that the RTL produces on the same clock are sent in the §4 priority order, but every CURSOR is sent. The RTL can overwrite a pending CURSOR.
