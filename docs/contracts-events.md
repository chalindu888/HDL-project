# Event Contract v2 (with v3 additions): Python backend ⇄ React frontend

Owner: **Agent 1**. Implemented by Agent 5 (backend) and Agent 2 (frontend).
Agents must not change this file.

## 1. Transport and envelope

- WebSocket: `ws://127.0.0.1:8765` (localhost only). One JSON object per message.
- Every message: `{ "v": 2, "type": "<type>", "ts": "<ISO-8601 UTC>", ... }`.
- On connect, the backend sends, in order: `status`, `vocabulary`,
  `settings`, `profiles`, `page`, `cursor`, `sentence`, `suggestions`, `history`.

## 2. Modes

| Mode | Started with | Who scans |
|------|--------------|-----------|
| `hardware` | `python -m intellicomm_backend --port COM5` | The **FPGA** (real switch or BTNC) |
| `simulation` | `python -m intellicomm_backend --simulate` | `mock_fpga.py` in the backend: a software copy of the FPGA scan engine that talks **the same 6-byte UART frames** over an in-memory link. The UI drives its switch with the keyboard (Space) or the mouse (on-screen switch button) |

- There is always **exactly one** scan controller. The React app **never** runs
  a scan timer.
- The backend never steps the cursor in hardware mode.
- The UI must show a clear **SIMULATION** banner whenever `status.mode == "simulation"`.

## 3. Backend → frontend

| `type` | Fields |
|--------|--------|
| `status` | `mode: "hardware"\|"simulation"`, `fpga_connected: bool`, `port: str\|null`, `fpga_host_mode: bool`, `protocol_version: int\|null`, `speech_available: bool`, `speech_enabled: bool`, `profile_id: str`, `emergency_active: bool`, `paused: bool` |
| `page` | see §5 |
| `cursor` | `token: int`, `level: "group"\|"item"`, `index: int` |
| `switch` | `event: "down"\|"short"\|"long"\|"very_long"\|"rejected"\|"long_reached"`, `held_ms: int` |
| `sentence` | `tokens: [{id, text}]`, `raw_text: str` (the tokens joined by spaces), `display_text: str` (with grammar assistance, see §6), `can_undo: bool` |
| `suggestions` | `words: [{id, text, score, source}]` (top-k, k ≤ 4), `phrases: [{id, text, score}]` (k ≤ 2), `model: {name, synthetic: bool}` |
| `spoken` | `text`, `source: "sentence"\|"phrase"\|"saved"\|"history"\|"emergency"\|"legacy"\|"test"`, `ref_id: str\|null`, `history_id: str\|null` |
| `emergency` | `active: bool`, `source: "switch"\|"button"\|"ui"\|"cleared"` |
| `history` | `entries: [{id, text, source, ts}]`, newest first, max 50 |
| `vocabulary` | `categories: [...]`, `word_groups: [...]`, `words: [...]` (core + extended + personal, hidden items included and flagged), `phrases: [...]`, `saved: [...]`. These are the item objects from `docs/vocabulary-model.md` |
| `settings` | `settings: {...}`, `consent: {...}`, `category_order`, `word_group_order` (the profile fields) |
| `profiles` | `profiles: [{id, display_name}]`, `active: str` |
| `ack` | `request_id: str`, `ok: bool`, `error: str\|null`, `result: any` |
| `error` | `code: str`, `message: str` (for example `serial_lost`, `bad_frame`, `protocol_mismatch`, `not_in_simulation`) |

## 4. Frontend → backend

`{ "v": 2, "type": "command", "command": "<name>", "request_id": "<uuid>", ...args }`

The backend answers every command with an `ack`, and sends updated state
events after any change.

| `command` | Args | Notes |
|-----------|------|-------|
| `sim_switch` | `action: "down"\|"up"` | **Simulation only.** It is rejected in hardware mode with `not_in_simulation` |
| `sim_button` | `button: "up"\|"down"\|"select"\|"back"\|"emergency"` | **Simulation only (v3).** Presses a simulated Nexys A7 board button (BTNU/BTND/BTNC/BTNL/BTNR). The mock FPGA applies protocol §3.2 exactly |
| `sim_select` | `index: int` | **Simulation only.** Mouse mode clicks a tile directly. It runs the same backend action as a `SELECT` |
| `get_state` | - | Sends the full snapshot again |
| `settings_update` | `patch: {...}` | Deep-merged into `profile.settings`. Scanning and press settings are sent to the FPGA (or the mock) through `SET_SCAN`/`SET_PRESS`. Values are validated against protocol ranges |
| `consent_update` | `store_history?: bool`, `learn_from_history?: bool` | |
| `vocab_add` | `item: {text, speech?, type, category, icon?}` | Returns `result.id` = `"u.<slug>"`, made unique |
| `vocab_update` | `id`, `changes: {text?, speech?, icon?, category?, type?, priority?}` | **IDs never change** |
| `vocab_set_hidden` | `id`, `hidden: bool` | Works for any item, including core words |
| `vocab_delete` | `id` | Only for user-defined items |
| `category_add` | `label`, `kind: "phrases"\|"words"`, `icon?`, `color?` | Returns `result.id` = `"ucat.<slug>"` |
| `category_reorder` | `kind`, `order: [id]` | |
| `category_set_hidden` | `id`, `hidden` | |
| `phrase_add` | `text`, `category?` | A caregiver-typed phrase. It is stored as a saved phrase, with tokens added when the text can be tokenized |
| `phrase_save_current` | - | Saves the current sentence |
| `phrase_delete` | `id` | |
| `history_clear` | - | |
| `speak_test` | `text?` | Voice test (source `test`) |
| `emergency_clear` | - | Sends UART `EMERGENCY_CLEAR` |
| `profile_select` | `id` | |
| `profile_create` | `display_name`, `copy_from?` | |

**Caregiver vs. user:** management commands (vocabulary, settings, profiles)
are meant for a caregiver using a mouse. **Communication navigation** comes
only from the scan engine: the FPGA, or the mock in simulation.

## 5. Page model (the backend composes pages)

```json
{ "type": "page", "token": 7, "page_id": "builder", "kind": "builder",
  "title": "Build a sentence", "breadcrumb": ["Home", "Build a sentence"],
  "groups": [ {"label": "Suggestions", "start": 0, "length": 4}, ... ],
  "items": [ {"index": 0, "kind": "prediction", "ref_id": "w.to", "label": "to",
              "icon": "", "color": "#…", "score": 0.41}, ... ] }
```

- Item `kind`: `word`, `phrase`, `category`, `word_group`, `action`, `prediction`, `phrase_prediction`.
- `groups` and `items` match exactly what was sent to the FPGA in `SET_GROUP`/`SET_PAGE`.
- Limits: ≤ 255 items, ≤ 16 groups. Groups should hold **≤ 6 items**.
  Long lists are split into several groups, not into separate pages.
- Action `ref_id`s: `act.back`, `act.home`, `act.builder`, `act.saved`,
  `act.history`, `act.emergency`, `act.speak`, `act.undo`, `act.delete_word`,
  `act.clear`, `act.save_phrase`, `act.confirm_speak`, `act.add_to_sentence`,
  `act.cancel`, `act.emergency_clear`.

### Standard pages

| `page_id` | Groups (in scan order) | Item behaviour |
|-----------|------------------------|----------------|
| `home` | **Quick**: Emergency, Build a sentence, Saved phrases, Recent · **Talk**: phrase categories 1–4 · **More**: remaining categories (following `category_order`, hidden ones skipped) | Category → `phrases:<id>` |
| `phrases:<cat>` | **Nav**: Back · phrases sorted by priority, 6 per group | Phrase → `confirm` (or speak directly if `confirm_before_speak` is false) |
| `confirm` | one flat group: **Speak it**, **Add to sentence**, **Cancel** | Speak → `spoken`, then back to the previous page · Add → tokens added to the sentence, go to `builder` |
| `builder` | **Suggestions** (top word predictions + phrase completions, left out if empty) · **Actions**: Speak, Undo, Delete word, Clear, Save phrase, Home · **Words**: the word groups in `word_group_order`, 6 per group | Prediction/word → append to the sentence, refresh the page · Word group → `words:<wg>` |
| `words:<wg>` | **Nav**: Back to sentence, plus up to 3 suggestions from this word group · the group's words (personal words first, then priority), 6 per group | Word → append, then back to `builder` if `return_to_builder_after_word`, else stay |
| `saved` | **Nav**: Back · saved phrases, 6 per group | → `confirm` |
| `history` | **Nav**: Back · last 12 spoken, 6 per group | → `confirm` |
| `emergency` | one flat group: emergency phrases, then **Clear emergency**, **Back** | Phrase → spoken **immediately** (no confirm step) |

### Navigation rules

- `BACK` from the FPGA (long press) goes to the parent page. On `home` it does
  nothing, but a new page is still sent so the FPGA leaves WAIT_PAGE.
- `IDLE` on any page except `home`, `builder` and `emergency` goes to the parent.
- `EMERGENCY(1)` goes to the `emergency` page and sends `emergency{active:true}`.
  If `settings.emergency.hold_speaks` is set, the backend speaks
  `p.i_need_help_now` **once**.
- After **every** `SELECT`, `BACK` or `EMERGENCY`, the backend **must** send a
  new page (a new token), even when the page is the same. The FPGA waits for it.
- A `SELECT` whose token is not current is dropped and logged.

## 6. Sentence and speech rules

- The sentence is a list of vocabulary IDs. The undo stack stores each earlier
  state: add, delete, clear and add-phrase can all be undone.
- `display_text` grammar assistance never adds, removes or swaps words for
  others with a different meaning. It may only:
  - capitalise the first letter
  - add a final `?` if the first token has `type: "question"` or is an
    auxiliary (`grammar.aux`), otherwise add `.`
  - write `a` as `an` before a vowel sound
  - fix spacing
- **One selection gives at most one speech action.** Speech happens only on
  `act.speak`, `act.confirm_speak`, an emergency-page phrase, the emergency
  hold (if enabled), `LEGACY_SPEAK`, or `speak_test`.
- Predictions are **never** added to the sentence or spoken automatically.
- Speaking a sentence adds a history entry, if `consent.store_history` is on.
  It updates the personal prediction counts **only if**
  `consent.learn_from_history` is on (off by default).

## 7. v3 additions (2026-12-08, normative)

The main user input is now the **board buttons** (protocol §3.2). Scanning is
slow and optional. Prediction is a **supporting** feature that can be turned off.

**Settings** (`profile.settings`):

| Field | Type / range | Default | Meaning |
|-------|--------------|---------|---------|
| `scanning.auto_advance` | bool | `true` | `false`: the backend sends `SET_SCAN` with period `0`. The highlight then moves only on button presses |
| `scanning.scan_period_ms` | 500–30000, step 100 | **30000** | Auto-advance step time |
| `scanning.first_item_dwell_ms` | 500–45000, step 100 | **30000** | Time on the first position of each level. Sent with `SET_DWELL` |
| `selection.show_suggestions` | bool | `true` | `false`: no **Suggestions** group in the builder, no suggestion items on word pages, and the `suggestions` event is sent with empty lists |

The other scanning and press fields and their ranges are unchanged.

**Protocol version:** `status.protocol_version` is `3` for the current
bitstream. The UI must warn if it is not 3 in hardware mode.

**Simulation input mapping** (the UI, simulation only, never when typing in a field):

| Key / on-screen control | Sends |
|-------------------------|-------|
| Space (hold/release), or the SWITCH button | `sim_switch` down/up: the external single switch |
| ArrowDown / ArrowRight | `sim_button` `down` |
| ArrowUp / ArrowLeft | `sim_button` `up` |
| Enter | `sim_button` `select` |
| Escape or Backspace | `sim_button` `back` |
| On-screen **Emergency (BTNR)** button only, no key | `sim_button` `emergency` |

In hardware mode none of these are sent. The real board buttons go straight
to the FPGA.

