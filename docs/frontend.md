# IntelliComm 2.0 frontend (React)

Owner: **Agent 2**. Code lives in `frontend/`. The frontend implements the UI side of
[`contracts-events.md`](contracts-events.md): Event Contract v2, including the **v3 additions in §7**.
That contract is its only interface to the backend.

**v3 in one paragraph.** The user's main input is the five **Nexys A7 board buttons**:

- BTND: next
- BTNU: previous
- BTNC: select
- BTNL: back
- BTNR: emergency

Auto-advance is slow and optional: 0.5–30 s, 30 s by default, or off. The external single switch
still works. Word prediction is an optional helper that the caregiver can turn off. The FPGA must
report `protocol_version` **3**.

## 1. Install, run, build, test

Requirements: Node 20 or later. It was developed with Node 25 and npm 11.

```bash
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173, connects to ws://127.0.0.1:8765
npm run build        # tsc --noEmit + vite build -> frontend/dist/
npm run typecheck    # tsc --noEmit only
npm test -- --run    # vitest, single run (jsdom)
```

To start the backend first, see [`contracts-events.md` §2](contracts-events.md#2-modes):

```bash
python -m intellicomm_backend --simulate      # simulation (mock FPGA, keyboard/mouse switch)
python -m intellicomm_backend --port COM5     # real FPGA
```

To use another backend address, add `?ws=ws://host:port` to the page URL.

The UI starts without a backend. It shows a red "Not connected to the IntelliComm backend"
banner and reconnects automatically: it waits 1 s, then 2 s, 4 s and 8 s, up to 10 s between tries.

## 2. Rules the UI follows

| Rule (from the contract or the brief) | Where it is enforced |
|---|---|
| The UI never advances the scan highlight. The highlight comes only from `cursor` events whose `token` matches the current `page.token` | `api/store.ts` `getHighlight`, `components/PageView.tsx` (has no timers). Tested with fake timers in `PageView.test.tsx` |
| Level `group` highlights the whole group. Level `item` highlights one item (the index counts across the whole page, see `protocol-uart.md` §3) | `getHighlight`, `PageView` |
| No hard-coded vocabulary. Pages, labels, icons and colours come from `page`/`vocabulary` events | All components. The only fixed glyphs are fallbacks for the 15 `act.*` actions in `Tile.tsx` (UI chrome) |
| Simulation input only works when `status.mode === "simulation"` | `App.tsx` (`useSimInput` enabled flag), `SimControls` (rendered only in simulation), `onSelect` only in simulation with tile clicking on |
| FPGA protocol must be 3. Warn in hardware mode otherwise | `StatusIndicators.tsx` `protocolMismatch()`. `null` (not yet known) and simulation are not flagged |
| Suggestions are optional | When `selection.show_suggestions` is `false`, the side panel is hidden. Empty lists show "No suggestions right now." The board shows whatever the backend composes |
| Predictions are shown, never inserted or spoken | `SuggestionsPanel` has no buttons and no handlers. Prediction tiles are ordinary board items that the user picks by scanning |
| The UI never speaks. The backend owns TTS | No `speechSynthesis` anywhere. `SpokenFeedback` only shows `spoken` events |
| Commands are never queued while offline | `api/client.ts` returns `ok:false, error:"not_connected"`. A queued switch press would act on a stale page |

## 3. Screens

**Communication view** (`#/`, the default). Scanning drives it; the user does not click it.

| # | Area | Shows |
|---|------|---------------|
| 1–4 | Board (`PageView`) | Any page: `home`, `phrases:*`, `words:*`, `saved`, `history`, `builder`, `confirm`, `emergency`. Groups are shown as labelled rows and items as large tiles |
| – | Board-button legend (`BoardButtonLegend`) | Always shown under the sentence bar, in **both** modes: "Board buttons: ▲ previous ▼ next ● select ◀ back ▶ emergency". It also shows the auto-advance state ("Auto-advance every 30 s" or "Auto-advance off"). In simulation it adds the key hints |
| 5 | Sentence bar (`SentenceBar`) | Always visible and sticky. `display_text` is shown large, with token chips (personal `u.*` words have dashed chips) and "Undo available / Nothing to undo" |
| 6 | Suggestions (optional helper) | Prediction tiles on the board (dashed blue border, "Suggestion" label, score bar), plus a display-only side panel built from the `suggestions` event (score bars, model name, "synthetic data" note). The panel is shown on `builder` and `words:*` pages, and only while `selection.show_suggestions` is not `false`. Empty lists show a calm empty state |
| 7 | Confirm | On `page_id: "confirm"` the page title is shown as very large centred text above Speak it / Add to sentence / Cancel |
| 8 | TTS feedback (`SpokenFeedback`) | The last `spoken` text, large, in an `aria-live="polite"` status region, with its source. A warning appears if speech is unavailable or turned off |
| 13 | Emergency (`EmergencyView`) | Full-screen red view while `emergency.active` (or `status.emergency_active`). It has an `role="alert"` heading, the emergency page (still scannable), and a large white **Clear emergency** button (`emergency_clear`). It replaces both views until the emergency is cleared |
| 14 | Connection status | Pills in the header (backend, mode, FPGA/port, protocol, speech, paused). A big red banner appears when the backend is offline, the FPGA is disconnected, or the protocol version is not 2 |
| – | Switch feedback (`SwitchFeedback`) | For the **external switch** only; in v3 the board buttons do not produce `switch` events. Built from `switch` events. While the switch is held, a CSS bar fills over `very_long_press_ms`, with a mark at `long_press_ms`. On `long_reached` it shows "Release now = Back · Keep holding = Emergency". Results show as "Short press — select", "Too short — ignored" and so on |

**Caregiver view** (`#/caregiver`) is a separate tab, used with a mouse and keyboard.

| # | Tab | Commands |
|---|-----|----------|
| 9 | History | List (newest first). **Clear history** asks for a second click before it sends `history_clear` |
| 10 | Saved phrases | `phrase_add` (typed phrase, optional category), `phrase_save_current`, `phrase_delete` (asks for a second click) |
| 11 | Vocabulary | Add word (`vocab_add`: text, speech, type, word group, icon). Lists words or phrases with category filter, search and a show-hidden option. **Edit** sends `vocab_update` with only the changed fields. **Hide/Unhide** sends `vocab_set_hidden`. **Delete** (user items only) sends `vocab_delete` |
| 11 | Categories | Phrase categories and word groups in scan order. ↑/↓ send `category_reorder` with the full new order. Hide/Unhide sends `category_set_hidden`. Add custom category sends `category_add` |
| 12 | Settings | Sections:<br>• **Highlight movement:** an "Auto-advance the highlight" toggle. When it is off, the auto-advance time and first-position time fields are disabled and a note explains that the highlight moves only on a board button press.<br>• External switch timing.<br>• Selection, including "Show word suggestions (optional helper)".<br>• Voice, display and emergency.<br>Values are checked before sending (§5). **Save** sends one `settings_update` with a minimal deep patch. **Test voice** sends `speak_test` |
| 12 | Profile & consent | `consent_update` toggles. Profile list with `profile_select`, and `profile_create` (optional `copy_from`) |
| 14 | Connection | All `status` fields, the backend URL, the current page and token, and the last backend `error`. **Refresh state** sends `get_state` |

If a command is not acknowledged, or its ack has `ok:false`, a dismissible notice appears below the
header. The exception is `sim_switch`, where a notice for every press would be noise.

## 4. Simulation input (contract §7)

This input is active only when `status.mode === "simulation"`. A yellow-and-black striped banner
reading **"SIMULATION — not real FPGA input"** is always shown while it applies.

| Key / on-screen control | Sends |
|---|---|
| Space hold/release, or the round **SWITCH** button (pointer down/up) | `sim_switch` down/up (the external single switch) |
| ArrowDown / ArrowRight, or pad **▼ Next (BTND)** | `sim_button {button:"down"}` |
| ArrowUp / ArrowLeft, or pad **▲ Previous (BTNU)** | `sim_button {button:"up"}` |
| Enter, or pad **● Select (BTNC)** | `sim_button {button:"select"}` |
| Escape / Backspace, or pad **◀ Back (BTNL)** | `sim_button {button:"back"}` |
| Pad **Emergency (BTNR)** only. There is no key | `sim_button {button:"emergency"}` |
| Click a tile, when "Click tiles to select them" is on (off by default, saved in `localStorage`) | `sim_select {index}` |

Rules (`components/useSimSwitch.ts`, `useSimInput`):

- **One command per press.** Each key sends exactly one `sim_button` on keydown. `KeyboardEvent.repeat` is
  ignored, and so is a key that is already held, even without the repeat flag.
- **Space** sends exactly one down and one up per press.
- **Ignored targets.** Nothing is sent while the focus is in an `input`, `select`, `textarea`,
  contenteditable element or `form`. Enter is also left alone on links, and on the on-screen pad
  (`data-native-keys`), so Enter on a focused pad button presses that button.
- **Modifiers.** Keys pressed with Ctrl, Alt or Meta are left to the browser.
- **When it is active.** Only in the communication view (or the emergency view), and only while the
  backend is connected. Mapped keys call `preventDefault`.
- **No stuck switch.** If the window loses focus or the mode changes while Space is held, `up` is sent.
- **Pad layout.** The on-screen pad copies the board, with Up on top, Left/Centre/Right in the middle
  and Down at the bottom. It is also shown inside the emergency view.
- **Hardware mode.** No sim controls are rendered, no keys are handled, and tiles are `<div>`s that
  cannot be clicked. The legend stays visible because the user presses the real board buttons.

The mock FPGA in the backend applies protocol §3.2 and moves the highlight. The UI only reports the presses.

## 5. Settings validation

Timing ranges come from `contracts-events.md` §7 (v3) and `protocol-uart.md` §5 (`SET_PRESS`), in ms.

| Setting | Range |
|---|---|
| `scanning.auto_advance` | bool. When `false`, the period and dwell fields are disabled and **not validated** |
| `scan_period_ms` | 500–30000, multiple of 100 (only when auto-advance is on) |
| `first_item_dwell_ms` | 500–45000, multiple of 100 (only when auto-advance is on) |
| `max_loops` | 1–9, whole number |
| `accept_ms` | 10–500, and less than `long_press_ms` |
| `long_press_ms` | 300–3000 |
| `very_long_press_ms` | ≤ 10000 and ≥ `long_press_ms + 500` |
| `voice.rate` | 80–300 *(UI choice, not in the contract)* |
| `voice.volume` | 0–1 *(UI choice)* |
| `visual.font_scale` | 1.0–2.0 *(UI choice)* |
| `selection.show_suggestions` | bool |

In v3, the UI checks the 100 ms step for the period and dwell (§7 states it). The other ms fields are
range-checked only. The backend stays the authority. An invalid
form shows a message under each bad field (`role="alert"`, `aria-invalid`) and is not sent.

## 6. Accessibility decisions

- **Text size:** the base size is `20px × font_scale`. The default scale before settings arrive
  is 1.25 (25 px). Everything is in `rem`, so `settings.visual.font_scale` scales the whole UI.
  - Tile labels are ≥ 1.05 rem.
  - The sentence is 2 rem.
  - The confirm text and emergency title are 2.4 rem.
  - Secondary labels (status pills, panel captions) are smaller (0.55–0.75 rem). They are not
    needed to communicate.
- **Contrast:** there are two themes, `dark-high-contrast` (default) and `light-high-contrast`,
  chosen through `settings.visual.theme`. The text and background pairs were chosen for AAA (7:1)
  by calculation; ratios are noted in `styles/tokens.css`.
  - The emergency view is white on `#B3001B` (about 12:1).
  - The Speak tile is white on `#0B6B3A` (about 6.5:1). That is AA for normal text and AAA for large text.
  - Category colours appear only as accents (a left bar, a tinted gradient on category tiles,
    swatches). Text is never placed on a raw category colour.
- **Scan highlight does not rely on colour alone:**
  - **Item:** an inverted fill (black on yellow `#FFD400`) with a 6 px ring (white in dark,
    black in light) and an extra black halo. The tile is scaled 1.06 and shows a "▶" marker.
    It gets `aria-current="true"` and hidden text "(highlighted)".
  - **Group:** a 6 px ring, a tinted background, a "▶" marker before the group label, a larger
    label and `aria-current`. Its tiles get a coloured border.
- **Targets:** tiles are at least 5.25 rem tall (≥ 105 px at scale 1). Caregiver buttons are at
  least 2.4 rem (≥ 48 px). The SWITCH button is 7 rem tall.
- **Motion:** `prefers-reduced-motion: reduce` turns off transitions and animations, the highlight
  scaling, and smooth scrolling. The hold bar then shows a static "held" state.
- **Live regions:**
  - The sentence uses `aria-live="polite"`, as does the last-spoken text (`role="status"`).
  - The emergency heading uses `role="alert"` (assertive).
  - The connection banner uses `role="alert"`.
  - Notices use `role="status"`.
  - Cursor moves are **not** announced. Scanning steps every 1–2 s, so announcing them would
    flood a screen reader. Users who scan visually are the target here, and this decision should be reviewed with users.
- **Structure:**
  - A skip link and landmarks: `header`, `nav` for Views and breadcrumbs, `main`, `aside` for feedback.
  - Page groups are `section`s labelled by their heading, and tiles sit in `role="list"`.
  - The caregiver area uses ARIA tabs (arrow keys, Home and End).
  - Every form control has a `<label>`, with hints and errors linked through `aria-describedby`.
  - Destructive actions ask for a second click.
- **Large pages:** pages of up to 255 items and 16 groups render without problems (tested). The active
  group is scrolled into view (`block: "nearest"`), and `scroll-margin` keeps it clear of the
  sticky sentence bar.

### Verification checklist

| Check | Status |
|---|---|
| v3 key mapping: one `sim_button` per press. Ignored for repeats or held keys, inputs, hardware mode, modifiers and links. No emergency key | Automated (`v3.test.tsx`) |
| v3 on-screen pad: five buttons with BTNx labels, one command per click, hidden in hardware, present in the emergency view | Automated |
| v3 legend in both modes; auto-advance state | Automated |
| v3 protocol check (`protocolMismatch`; banner for v2 in hardware, none for v3, null or simulation) | Automated |
| v3 settings: auto-advance patch and disabled fields, `show_suggestions` patch, 30000 accepted, 30100 rejected, step 100 | Automated |
| Suggestions hidden when disabled; empty state when there are none | Automated |
| Contract parsing of all 14 event types, and rejection of malformed or over-limit pages | Automated (`parse.test.ts`) |
| Reducer for every event type, stale-cursor handling, emergency sync | Automated (`store.test.ts`) |
| WebSocket client: envelope, request_id/ack matching, timeout, reconnect backoff, no offline queue | Automated, with a fake socket (`client.test.ts`) |
| Group and item highlight, stale token, 255/16 page, scroll into view | Automated (`PageView.test.tsx`) |
| No timer moves the highlight (60 s of fake time, zero pending timers) | Automated |
| Space sends down/up once per press. Ignored for repeats, hardware mode, inputs, the caregiver view. Released on blur | Automated (`App.test.tsx`) |
| Simulation banner only in simulation; sim controls hidden in hardware | Automated |
| `sim_select` only in sim + mouse; tiles not clickable in hardware | Automated |
| The suggestions display never sends commands | Automated |
| Emergency view appears and disappears; the clear action sends `emergency_clear` | Automated |
| Settings send a minimal `settings_update` patch; range validation blocks sending | Automated (`caregiver.test.tsx`) |
| `vocab_add` / `vocab_update` / hide / delete, category reorder/hide/add, history, saved phrases, consent, profiles | Automated |
| `tsc --noEmit` and `vite build` | Automated (`npm run build`) |
| Screen reader behaviour (NVDA / Narrator / VoiceOver) | **Manual: not done** |
| Measured contrast audit in a real browser (axe, Lighthouse, Colour Contrast Analyser) | **Manual: not done.** Ratios were calculated by hand from the tokens |
| Visual review in a real browser at font scales 1.0 / 1.25 / 2.0, in both themes | **Manual: not done** (no browser was available to the agent) |
| End-to-end with the real backend (`--simulate`) and with the FPGA | **Manual: not done.** The backend was being built in parallel |
| Reduced-motion behaviour in a real browser | **Manual** |
| Emoji rendering on the target laptop (Segoe UI Emoji) | **Manual** |

## 7. Component architecture

```
src/
  main.tsx                 entry; AppProvider(url) + App
  App.tsx                  shell: header (brand, Views nav, status pills), banners, routing
                           (#/ vs #/caregiver), theme/font-scale from settings, Space-switch hook,
                           emergency takeover
  api/
    types.ts               typed mirror of the contract (events, commands, vocabulary, settings)
    parse.ts               runtime validation of incoming messages (envelope v2, per-type fields,
                           page limits ≤255 items / ≤16 groups / group ranges)
    client.ts              IntelliCommClient: WebSocket, reconnect backoff, request_id → ack promises,
                           ack timeout, no offline queue; injectable socket factory for tests
    store.ts               pure reducer (AppState), getHighlight(page, cursor)
    AppContext.tsx         React context: { state, send(command, args), dispatch }
    validation.ts          protocol ranges, validateSettings, diffSettings (minimal patch)
  components/
    PageView.tsx           generic page renderer (groups → rows, items → Tile), highlight, scroll
    Tile.tsx               one item; kind-specific styling; button only when onSelect is given
    SentenceBar.tsx, SuggestionsPanel.tsx, SpokenFeedback.tsx, SwitchFeedback.tsx
    SimControls.tsx        simulation panel: board-button pad, SWITCH, "click tiles" toggle
    useSimSwitch.ts        useSimInput: Space → sim_switch, arrows/Enter/Esc/Backspace → sim_button
    BoardButtons.tsx       BoardButtonLegend (both modes) + BoardButtonPad (simulation, Nexys A7 layout)
    EmergencyView.tsx, StatusIndicators.tsx (SimulationBanner, ConnectionStatus, ConnectionWarning),
    Notices.tsx
  screens/
    CommunicationScreen.tsx
    CaregiverScreen.tsx    tabs → caregiver/{History,SavedPhrases,Vocabulary,Categories,Settings,
                           Profile,Status}Panel.tsx, caregiver/ui.tsx (Field, Toggle, ConfirmButton)
  styles/tokens.css        theme tokens (two high-contrast themes)
  styles/app.css           layout and components (plain CSS, no UI kit)
  test/                    vitest + Testing Library; fixtures/ built from shared/vocabulary and the
                           sample profile; harness.tsx renders with a real reducer and a spy `send`
```

The data flow goes one way: socket → `parseServerMessage` → `reducer` → components. User and
caregiver actions only call `send(command, args)`. The backend answers with state events, so the UI
never updates communication state optimistically.

Runtime dependencies are `react` and `react-dom` only.

## 8. Contract points the UI had to interpret

1. **Confirm page text.** §5 does not say which field holds the phrase being confirmed. The UI shows
   `page.title` as the large confirm text, so the backend should put the phrase text in `title`
   for `page_id: "confirm"`.
2. **Item `index` at item level** is read as an index across the whole page
   (`protocol-uart.md` §3: "cursor = absolute item index"). The `page.items[].index` field is shown as-is.
3. **Pages with no groups** (`groups: []`) are drawn as one unlabelled row. A one-group "flat" page
   shows its group label.
4. **The `vocabulary` event** has separate `categories` (phrase categories) and `word_groups`. The UI
   assumes custom `ucat.*` categories appear in the matching list by `kind`.
5. **`settings.category_order` / `word_group_order`** set the caregiver list order. Items missing
   from the list are placed after the listed ones, sorted by their `order` field. `category_reorder` sends the full
   reordered list for one `kind`.
6. **`ts`** is not required by the parser. Messages without it are accepted, so a backend that
   leaves it out still works.
7. **`voice.rate`/`volume`, `font_scale` ranges** are not in the contract, so the UI chose the limits in §5.
8. **Step sizes:** only the period and dwell are checked for the 100 ms step, which §7 states (see §5).
9. **`emergency` page while not active.** The red takeover follows only `emergency.active` /
   `status.emergency_active`, not `page_id`. If the backend shows the `emergency` page without
   raising emergency, it appears as a normal board.
10. **Versions.** The `"v": 2` WebSocket envelope (§1) and the FPGA `protocol_version` 3 (§7) are
   separate. They are `ENVELOPE_VERSION` and `FPGA_PROTOCOL_VERSION` in `api/types.ts`.
11. **`protocol_version: null` in hardware** (no heartbeat yet) is not flagged as a mismatch. If the FPGA
   is disconnected, that banner takes priority.
12. **Dwell when auto-advance is off.** §7 only says the period becomes 0. The UI also disables and
   skips validation of `first_item_dwell_ms`, because it only times auto-advance (protocol §3.2).
13. **ArrowLeft and ArrowRight** map to previous and next, as in §7. They do not map to back and
   emergency, even though BTNL and BTNR sit left and right on the board. The legend and pad make
   this explicit.
14. **Missing v3 fields from an older backend.** A missing `auto_advance` or `show_suggestions` is
   treated as `true`, the §7 default.
