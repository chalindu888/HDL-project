# User Settings and Live Demonstration (Hardware Mode)

This guide follows **[fpga-board-setup.md](fpga-board-setup.md)**. It
assumes the board is programmed, the backend is running with `--port COMx`,
and the browser shows **Mode: Hardware** and **FPGA: connected**, with **no
SIMULATION banner**.

It has three parts:

1. Adjusting the system to the person who will use it.
2. A rehearsed, step-by-step live demonstration.
3. A checklist for the day.

---

## Part 1: Settings for the real user

Every scanning and switch setting is in **Caregiver → Settings**. The
laptop sends them to the **FPGA**, which does the timing. Changes take effect
immediately and are saved in the user's profile.

### 1.1 How the user controls it (explain this to the user)

**Main input: the 5 board buttons.**

| Button | Result |
|--------|--------|
| **BTND** (down) | Move the highlight to the **next** option |
| **BTNU** (up) | Move the highlight to the **previous** option |
| **BTNC** (centre) | **Select** the highlighted row or option |
| **BTNL** (left) | **Back** |
| **BTNR** (right) | **Emergency**, from anywhere |

Each press does one thing; holding a button does not repeat it. If the user
does nothing, the highlight moves by itself after the auto-advance time
(30 s by default), or never if auto-advance is off.

**Optional: a single external switch** (for users who can press only one
switch). It works at the same time as the buttons:

| Action | Result |
|--------|--------|
| **Tap** (press and release quickly) | Choose the highlighted option |
| **Hold, then release** (between "Long press" and "Very long press") | Go back |
| **Keep holding** until "Very long press" | Emergency, from anywhere |
| Tap shorter than "Accept time" | Ignored, so tremors and accidental bumps do nothing |

The highlight moves in **two steps**. First it moves over the rows (groups).
When the user selects a row (BTNC), it moves over the options inside that
row. Every sub-page also has a **Back** tile.

For the external switch, the on-screen **Switch** panel shows a hold-progress
bar marked *Select → Back → Emergency*.

### 1.2 Scanning and switch settings

| Setting (Caregiver → Settings) | Allowed range | Default | How to tune it |
|---|---|---|---|
| **Auto-advance the highlight** | on/off | on | **Off:** the highlight moves *only* when the user presses BTND/BTNU. **On:** it also moves by itself after the time below |
| **Scan period** (auto-advance time) | 500–30000 ms | 30000 | How long the highlight waits before moving by itself. A button press restarts this wait |
| **First-item dwell** | 500–45000 ms | 30000 | The wait on the first option of every row and list |
| **Maximum loops** | 1–9 | 3 | Full passes with no press before the system steps back out by itself. This stops the user getting stuck in a sub-menu |
| **Accept time** | 10–500 ms | 100 | Presses shorter than this are ignored. Raise it (150–300 ms) for a user with tremor or spasms. Lower it if real taps are being missed |
| **Long press** | 300–3000 ms | 1000 | How long to hold for **Back**. Raise it if the user goes back by accident |
| **Very long press** | 800–10000 ms, and at least Long press + 500 ms | 3000 | How long to hold for **Emergency**. Not so short that it fires by accident, and not so long that the user cannot hold it. Some users cannot hold for 3 s; they can use the **Emergency** tile on Home instead (one tap from the first row) |

**Tuning method** (about 10 minutes with the user):
1. Set scan period 2500, dwell 3750, accept 150.
2. Ask the user to pick 5 named tiles on Home. Count the misses: picked the
   wrong tile, or waited a whole loop.
3. If there were 0 or 1 misses, lower the scan period by 250 ms and repeat.
   If there were 2 or more, raise it by 250 ms. Stop when they are
   comfortable and accurate.
4. Ask them to go **Back** 3 times. Adjust **Long press** until it works
   without accidental emergencies.
5. Write the final values in the record in Part 3.

### 1.3 Selection, voice and display

| Setting | Recommendation |
|---------|----------------|
| **Ask before speaking a phrase** | **On** for new users. A ready-made phrase opens a "Speak it / Add to sentence / Cancel" step, which prevents phrases being spoken by mistake. Turn it off for experienced users to save one selection |
| **Return to the sentence after choosing a word** | **On**. After each word the user goes back to the sentence builder, where the suggestions for the next word are waiting |
| **Voice enabled / rate / volume** | Rate 140–170 words per minute is easy to follow. Use **Test the voice** to check, and set the Windows volume too |
| **Theme** | Dark high-contrast or light high-contrast, whichever the user reads more easily in the room's lighting |
| **Text size (×)** | 1.25 to 1.5 for viewing from a bed or wheelchair, 1.0 at a desk |
| **Show icons on tiles** | On. The pictures help recognition |
| **Speak "I need help now" when emergency is held** | **On**, so a held emergency is spoken straight away |

### 1.4 Personalise the vocabulary (Caregiver tab)

Do this **with** the user, asking what *they* want to say:

1. **Vocabulary → Add word:** names of family and friends (type *name*,
   group *People*), activities they like doing (group *Doing words*), their hobbies (group *Interests*), and places they go.
   Personal words appear **first** in their group.
2. **Hide** words they will never use. Fewer tiles means faster scanning.
   Nothing is deleted; you can unhide it later.
3. **Categories:** put the categories in the order they use most, so the
   most-used are scanned first. You can also add a custom category.
4. **Saved phrases:** add 3–5 sentences they say often. They become one
   tap away under **Saved phrases** on Home.
5. **Profile → Consent:**
   - *Store spoken sentences in history* (keeps the **Recent** list).
   - *Learn from history to improve suggestions*: **off by default**. Turn it
     on **only if the user agrees**. All data stays on this laptop in `data/`.

Each user can have their own **profile** (Caregiver → Profile → Create a
profile), with their own settings and words.

---

## Part 2: Live demonstration script (hardware, no simulation)

**Setup before the audience arrives**

- Board programmed, with the DONE LED on.
- Backend running with `--port COMx`.
- Browser open on `http://127.0.0.1:5173`, full-screen (F11), on the
  **Communicate** tab.
- Header shows **Hardware** and **FPGA: connected**. **No SIMULATION banner.**
- The board's display decimal point is lit (host mode), and LED 13 blinks.
- Volume up. Settings tuned for the demonstrator. For a demo audience, a
  **use the buttons (BTND/BTNU/BTNC)** to move. The 30 s auto-advance is then only a fallback. Or set the scan period to 3000–5000 ms if you want to show automatic scanning.
- Practise the whole script twice beforehand.

The demonstrator uses **only the board buttons**: BTND next, BTNU previous,
BTNC select, BTNL back, BTNR emergency. An external switch also works if fitted. **Do not touch the keyboard or mouse**
during Steps 1–6.

### Step 0: Introduce it (30 s)
> "Everything you'll see is controlled with the FPGA board's buttons. The
> FPGA reads the buttons, moves the highlight and decides what is selected.
> The laptop only shows the screen and speaks."

Point at the board: the LEDs count as the highlight moves on screen. That
shows the scanning is coming from the FPGA.

### Step 1: Build an original sentence (the main point)
Target: **"I want to talk about my idea."** This sentence is *not* stored
anywhere as a ready-made phrase.

1. Home: the **Quick** row is highlighted first. Press **BTNC** to open it, **BTND** to move to **Build a sentence**, then **BTNC**.
   (Throughout: **BTND/BTNU** move, **BTNC** selects, **BTNL** goes back.)
2. Watch the **Suggestions** row (the first row). If **I** is there, select the
   row (BTNC), move to **I** (BTND) and select it (BTNC). If not, go to the **I / you / we** row and pick **I**.
3. Each time you return to the builder, **check Suggestions first**. After
   "I", *want* is usually suggested. Explain:
   > "The system suggests likely next words, but it never adds a word by
   > itself. The user always chooses."
4. Continue with *want → to → talk → about → my → idea*. Use Suggestions
   when the word is there. Otherwise, find each word in its word group:

   | Word | Word group (in the builder's word rows) |
   |------|------------------------------------------|
   | I, my | **I / you / we** |
   | want, talk | **Doing words** |
   | to, about | **Little words** |
   | idea | **Things** |

   The row labelled **Actions** (Speak, Undo, Delete word, Clear, Save
   phrase, Home) controls the sentence itself. It is not a word group.
5. Show recovery once: add a wrong word on purpose, then use **Undo** (or
   **Delete word**) from the Actions row.
6. Choose **Speak** in the Actions row. The laptop speaks the sentence, and
   it appears under **Last spoken**.

### Step 2: Express an emotion
Home → **Talk** row → **Feelings** → for example **"I feel happy."** →
**Speak it**.
> "Ready-made phrases cover feelings, needs, chat, questions, learning,
> interests and health. They are quick when you need them."

### Step 3: Ask a question
Home → **Questions** → for example **"What are we doing today?"** → **Speak it**.

### Step 4: Add a custom word (the caregiver does this)
Now switch to the **Caregiver** tab with the mouse. This is the caregiver's
role, not the user's.
1. **Vocabulary → Add word:** for example the name **"Nimal"**, type *name*,
   group *People*.
2. Back on **Communicate**, with the board buttons: Build a sentence → **People**
   group → **Nimal** is listed first. Build **"I miss Nimal"** → **Speak**.

### Step 5: Save a phrase
With the sentence still showing, choose **Save phrase** in the Actions row.
Go to Home → **Saved phrases**. The new phrase is there, one tap away from
now on.

### Step 6: Emergency
Press **BTNR**. (With an external switch: hold it until the hold bar reaches *Emergency*, 3 s by default.)
- The screen turns red, the laptop says "I need help now!", and **LED 15**
  lights on the board.
- The emergency page offers urgent phrases (for example *I cannot breathe*,
  *Please call my family*). These speak on a single tap.
- Clear the emergency with **Clear emergency** on screen. LED 15 goes off.

### Step 7: Safety fallback (optional, impressive)
Stop the backend (Ctrl+C). After about 5 s the board's decimal point turns
off, and it returns to **standalone mode**: the original 24-message menu on
the board's own LEDs and display, still usable with the board buttons. Restart the backend and it takes control again.
> "If the laptop fails, the FPGA still works on its own."

### What to say about the system's limits (be honest)
- The prediction model was trained on **synthetic** example sentences, not
  real users' conversations.
- The efficiency figures in `docs/ml-evaluation.md` are **model-based
  estimates**, not a user study.
- This is a **student prototype, not a medical device**. The emergency
  feature must not be relied on to summon help.

---

## Part 3: Demo-day checklist and record

| ✔ | Check |
|---|-------|
| ☐ | Board programmed from the **current** `rtl/` (otherwise you get `protocol_mismatch`) |
| ☐ | Correct COM port. Not COM3/COM5 (Bluetooth) |
| ☐ | Browser: Hardware, FPGA connected, no SIMULATION banner |
| ☐ | Board: decimal point lit, LED 13 blinking |
| ☐ | Voice tested (Caregiver → Settings → Test the voice), volume up |
| ☐ | Settings tuned for the demonstrator (values below) |
| ☐ | Demo profile prepared: custom word not yet added (it is added live in Step 4) |
| ☐ | Whole script rehearsed twice |

**Settings used**

| Scan period | First-item dwell | Max loops | Accept | Long press | Very long press | Voice rate |
|---|---|---|---|---|---|---|
| | | | | | | |

**Demo results** (as evidence for the report)

| Step | Worked? | Selections used | Time taken | Notes |
|------|---------|-----------------|------------|-------|
| 1. Original sentence | | | | Suggestions used for which words? |
| 2. Emotion | | | | |
| 3. Question | | | | |
| 4. Custom word | | | | |
| 5. Saved phrase | | | | |
| 6. Emergency | | | | |
| 7. Fallback | | | | |
