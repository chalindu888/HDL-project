"""The application state machine.

Inputs:
* FPGA frames (``handle_frame``) from the serial link or the mock
* UI commands (``handle_command``) from the WebSocket server
* a periodic ``tick(now)`` (PING every 1 s, heartbeat watchdog)

Outputs:
* PC->FPGA frames through ``link.send``
* UI events through ``emit(type, payload)``
* speech through ``speech.speak``

How a SELECT becomes an action
------------------------------
1. Drop it if its token is not the current page token.
2. Look up the item at that index on the current page.
3. Run the item's action (append a word, open a page, speak...).
4. ALWAYS send a new page (new token), even if it is the same page, because
   the FPGA waits in WAIT_PAGE until a page arrives.
"""

from __future__ import annotations

import copy
import logging
import time
from typing import Any, Callable, Optional

from . import grammar
from . import protocol as P
from . import settings as SET
from .link import Link
from .pages import PageComposer, PageSpec, builder_spec, home_spec, item_at, same_layout
from .prediction import PredictionService
from .sentence import Sentence
from .storage import ProfileStore
from .vocabulary import Vocabulary, VocabError

log = logging.getLogger(__name__)

PING_INTERVAL_S = 1.0
HEARTBEAT_TIMEOUT_S = 3.0
BAD_FRAME_REPORT_S = 5.0
EMERGENCY_HOLD_PHRASE = "p.i_need_help_now"
NO_PARENT_IDLE = {"home", "builder", "emergency"}


class CommandError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class Controller:
    def __init__(self, store: ProfileStore, profile_id: str, link: Link, speech: Any,
                 ngram_predictor: Any = None,
                 emit: Optional[Callable[[str, dict], None]] = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.store = store
        self.link = link
        self.speech = speech
        self.ngram_predictor = ngram_predictor
        self.emit_fn = emit or (lambda t, p: None)
        self.clock = clock
        self.mode = link.mode

        self.sentence = Sentence()
        self.token = 255  # first page gets token 0
        self.page: Optional[dict] = None
        self.spec: PageSpec = home_spec()
        self.cursor: Optional[dict] = None
        self.emergency_active = False
        self.paused = False
        self.fpga_host_mode = False
        self.protocol_version: Optional[int] = None
        self.protocol_ok = True
        self.fpga_connected = link.mode == "simulation"
        self.bad_frames = 0
        self.stale_dropped = 0
        self._last_bad_report = -1e9
        self._last_ping = -1e9
        self._last_heartbeat: Optional[float] = None
        self._nonce = 0
        self._now = clock()
        self.started = False

        link.on_frame = self.handle_frame
        link.on_connection = self.on_connection
        link.on_bad_frames = self.on_bad_frames

        self._load_profile(profile_id)

    # ================================================================ setup
    def _load_profile(self, profile_id: str) -> None:
        self.vocab = Vocabulary(self.store, profile_id)
        self.prediction = PredictionService(self.ngram_predictor, self.vocab.phrases(),
                                            self.vocab.words())
        self.composer = PageComposer(self.vocab, self._word_suggestions,
                                     self._phrase_suggestions)
        self.sentence.reset()
        self._apply_voice()

    def start(self) -> None:
        """Send settings and the home page. Call once the link exists."""
        self.started = True
        self._send_settings()
        self.show(home_spec())

    def emit(self, type_: str, payload: dict) -> None:
        try:
            self.emit_fn(type_, payload)
        except Exception:
            log.exception("emit %s failed", type_)

    # ============================================================ snapshots
    def status_payload(self) -> dict:
        return {
            "mode": self.mode,
            "fpga_connected": bool(self.fpga_connected),
            "port": self.link.port,
            "fpga_host_mode": bool(self.fpga_host_mode),
            "protocol_version": self.protocol_version,
            "speech_available": bool(getattr(self.speech, "available", False)),
            "speech_enabled": bool(self.vocab.settings["voice"].get("enabled", True)),
            "profile_id": self.vocab.profile_id,
            "emergency_active": self.emergency_active,
            "paused": self.paused,
        }

    def sentence_payload(self) -> dict:
        toks = [self._token_obj(t) for t in self.sentence.tokens]
        return {
            "tokens": [{"id": t["id"], "text": t["text"]} for t in toks],
            "raw_text": grammar.raw_text(toks),
            "display_text": grammar.display_text(toks),
            "can_undo": self.sentence.can_undo,
        }

    def suggestions_payload(self) -> dict:
        words = []
        for s in self._word_suggestions(None, 4):
            w = self.vocab.get(s["id"])
            if w:
                words.append({"id": s["id"], "text": w["text"], "score": s["score"],
                              "source": s["source"]})
        phrases = []
        for s in self._phrase_suggestions():
            p = self.vocab.get(s["id"])
            if p:
                phrases.append({"id": s["id"], "text": p["text"], "score": s["score"]})
        return {"words": words, "phrases": phrases, "model": self.prediction.model_info}

    def profiles_payload(self) -> dict:
        return {"profiles": self.store.list_profiles(), "active": self.vocab.profile_id}

    def cursor_payload(self) -> dict:
        if self.cursor is not None:
            return dict(self.cursor)
        return {"token": self.token, "level": "item", "index": 0}

    def snapshot(self) -> list[tuple[str, dict]]:
        """Messages sent to a new client, in the contract's order."""
        return [
            ("status", self.status_payload()),
            ("vocabulary", self.vocab.vocabulary_event()),
            ("settings", self.vocab.settings_event()),
            ("profiles", self.profiles_payload()),
            ("page", dict(self.page) if self.page else {}),
            ("cursor", self.cursor_payload()),
            ("sentence", self.sentence_payload()),
            ("suggestions", self.suggestions_payload()),
            ("history", self.vocab.history_event()),
        ]

    def _emit_status(self) -> None:
        self.emit("status", self.status_payload())

    def _emit_sentence(self) -> None:
        self.emit("sentence", self.sentence_payload())
        self.emit("suggestions", self.suggestions_payload())

    # ============================================================ helpers
    def _token_obj(self, tid: str) -> dict:
        w = self.vocab.get(tid)
        if w is None:
            return {"id": tid, "text": tid, "speech": tid, "type": None, "grammar": {}}
        return w

    def _user_model(self) -> Optional[dict]:
        if self.vocab.consent.get("learn_from_history"):
            return self.vocab.user_model
        return None

    def _suggestions_on(self) -> bool:
        return bool(self.vocab.settings.get("selection", {}).get("show_suggestions", True))

    def _word_suggestions(self, wg: Optional[str], k: int) -> list[dict]:
        if not self._suggestions_on():
            return []
        words = self.vocab.visible_words()
        if wg is not None:
            words = [w for w in words if w.get("category") == wg]
        cands = {w["id"] for w in words}
        return self.prediction.words(self.sentence.tokens, cands, k, self._user_model())

    def _phrase_suggestions(self) -> list[dict]:
        if not self._suggestions_on():
            return []
        phrases = [p for p in self.vocab.phrases() + self.vocab.saved_phrases()
                   if not p["hidden"]]
        return self.prediction.phrases(self.sentence.tokens, phrases, 2)

    def _apply_voice(self) -> None:
        v = self.vocab.settings.get("voice", {})
        try:
            self.speech.configure(v.get("rate"), v.get("volume"), v.get("voice_id"))
        except Exception:
            log.exception("speech configure failed")

    def _fpga_ok(self) -> bool:
        return self.protocol_ok

    def _send(self, frame: P.Frame) -> None:
        if not self._fpga_ok() and not isinstance(frame, P.Ping):
            log.debug("not sending %s: protocol mismatch", frame.NAME)
            return
        log.debug("PC -> FPGA %s", P.describe(frame))
        try:
            self.link.send(frame)
        except Exception:
            log.exception("link send failed")

    def _send_settings(self) -> None:
        try:
            frames = SET.scan_frames(self.vocab.settings)
        except SET.SettingsError as exc:
            log.error("profile scanning settings invalid (%s); using protocol defaults", exc)
            frames = (P.SetScan(), P.SetDwell(), P.SetPress())
        for f in frames:
            self._send(f)

    # =============================================================== pages
    def show(self, spec: PageSpec, force: bool = True) -> None:
        """Compose ``spec`` and send it with a NEW token.

        ``force=False`` (caregiver edits) skips sending when nothing visible
        changed, so the scan position is not reset for no reason.
        """
        page = self.composer.compose(spec)
        if not force and self.page is not None and same_layout(page, self.page) \
                and spec.page_id == self.spec.page_id:
            self.spec = spec
            return
        self.token = (self.token + 1) % 256
        page = {"token": self.token, **page}
        self.spec = spec
        self.page = page
        groups = page["groups"]
        for g, grp in enumerate(groups):
            self._send(P.SetGroup(g, grp["start"], grp["length"]))
        self._send(P.SetPage(self.token, len(page["items"]), len(groups)))
        level = "group" if len(groups) >= 2 else "item"
        self.cursor = {"token": self.token, "level": level, "index": 0}
        self.emit("page", page)

    def refresh(self) -> None:
        """Rebuild the current page after a caregiver change (no-op if same)."""
        if self.page is not None:
            self.show(self.spec, force=False)

    def _parent(self, spec: Optional[PageSpec] = None) -> PageSpec:
        spec = spec or self.spec
        return spec.parent or home_spec()

    # ============================================================== frames
    def handle_frame(self, f: P.Frame) -> None:
        log.debug("FPGA -> PC %s", P.describe(f))
        if isinstance(f, P.Heartbeat):
            self._on_heartbeat(f)
        elif isinstance(f, P.Cursor):
            if self._current(f.token, "CURSOR"):
                self.cursor = {"token": f.token,
                               "level": "group" if f.level == P.LEVEL_GROUP else "item",
                               "index": f.index}
                self.emit("cursor", dict(self.cursor))
        elif isinstance(f, P.Switch):
            name = P.SWITCH_EVENT_NAMES.get(f.event)
            if name:
                self.emit("switch", {"event": name, "held_ms": f.held * 10})
        elif isinstance(f, P.Select):
            if self._current(f.token, "SELECT"):
                self.do_select(f.index)
        elif isinstance(f, P.Back):
            if self._current(f.token, "BACK"):
                self.show(self._parent() if self.spec.kind != "home" else home_spec())
        elif isinstance(f, P.Emergency):
            if f.raised:
                self.raise_emergency({0: "switch", 1: "button"}.get(f.source, "switch"))
            else:
                self._set_emergency_cleared()
        elif isinstance(f, P.Idle):
            if self._current(f.token, "IDLE") and self.spec.kind not in NO_PARENT_IDLE:
                self.show(self._parent())
        elif isinstance(f, P.Ack):
            if f.status != P.ACK_OK:
                name = P.PC_TO_FPGA.get(f.command, P.Frame).NAME
                msg = f"FPGA rejected {name} (status {f.status}, value {f.echo})"
                log.error(msg)
                self.emit("error", {"code": "fpga_rejected", "message": msg})
        elif isinstance(f, P.LegacySpeak):
            p = self.vocab.phrase_by_legacy_id(f.msg_id)
            if p is None:
                log.warning("LEGACY_SPEAK for unknown msg_id %d", f.msg_id)
            else:
                self.speak(p["text"], p.get("speech") or p["text"], "legacy", p["id"],
                           p.get("tokens"))
        elif isinstance(f, P.PredictResult):
            log.info("FPGA PREDICT_RESULT %02X %02X %02X", f.top1, f.top2, f.top3)
        elif isinstance(f, P.LegacyState):
            log.info("FPGA legacy state=%d cat=%d msg=%d", f.state, f.cat_id, f.msg_id)

    def _current(self, token: int, what: str) -> bool:
        if self.page is not None and token == self.token:
            return True
        self.stale_dropped += 1
        log.info("dropping stale %s (token %d, current %d)", what, token, self.token)
        return False

    def _on_heartbeat(self, f: P.Heartbeat) -> None:
        self._last_heartbeat = self._now
        changed = False
        if f.version != P.PROTOCOL_VERSION:
            if self.protocol_ok or self.protocol_version != f.version:
                msg = (f"FPGA speaks protocol v{f.version}, backend needs "
                       f"v{P.PROTOCOL_VERSION}; hardware mode refused")
                log.error(msg)
                self.emit("error", {"code": "protocol_mismatch", "message": msg})
            self.protocol_ok = False
            changed = True
        elif not self.protocol_ok:
            self.protocol_ok = True
            changed = True
        if self.protocol_version != f.version:
            self.protocol_version = f.version
            changed = True
        if not self.fpga_connected and self.link.connected:
            self.fpga_connected = True
            changed = True
        if self.fpga_host_mode != f.host_mode or self.paused != f.paused:
            self.fpga_host_mode, self.paused = f.host_mode, f.paused
            changed = True
        if changed:
            self._emit_status()
        # FPGA fell back to standalone (or just booted): put it back in host mode.
        if self.protocol_ok and not f.host_mode and self.started:
            log.info("FPGA not in host mode; re-sending settings and page")
            self._send_settings()
            self.show(self.spec)

    def on_connection(self, connected: bool) -> None:
        log.info("link %s", "connected" if connected else "lost")
        if not connected:
            self.fpga_connected = False
            self.fpga_host_mode = False
            self.emit("error", {"code": "serial_lost",
                                "message": f"serial link {self.link.port} lost; reconnecting"})
            self._emit_status()
        else:
            self._last_heartbeat = None
            if self.started:
                self._send_settings()
                self.show(self.spec)
            self._emit_status()

    def on_bad_frames(self, n: int, message: str) -> None:
        self.bad_frames += n
        log.warning("dropped %d bad frame(s): %s (total %d)", n, message, self.bad_frames)
        if self._now - self._last_bad_report >= BAD_FRAME_REPORT_S:
            self._last_bad_report = self._now
            self.emit("error", {"code": "bad_frame",
                                "message": f"{message} (total bad frames: {self.bad_frames})"})

    def tick(self, now: Optional[float] = None) -> None:
        self._now = self.clock() if now is None else now
        if self._now - self._last_ping >= PING_INTERVAL_S:
            self._last_ping = self._now
            self._nonce = (self._nonce + 1) % 256
            self._send(P.Ping(self._nonce))
        if self.mode == "hardware" and self.fpga_connected and self._last_heartbeat is not None \
                and self._now - self._last_heartbeat > HEARTBEAT_TIMEOUT_S:
            log.warning("no FPGA heartbeat for %.0f s", HEARTBEAT_TIMEOUT_S)
            self.fpga_connected = False
            self._emit_status()

    # ============================================================ actions
    def do_select(self, index: int) -> None:
        """Run the action of item ``index`` and ALWAYS send a new page."""
        item = item_at(self.page or {}, index)
        if item is None:
            log.warning("SELECT of index %r outside page %s", index, self.spec.page_id)
            self.show(self.spec)
            return
        try:
            nxt = self._action(item)
        except Exception:
            log.exception("action for %s failed", item)
            nxt = self.spec
        self.show(nxt)

    def _action(self, item: dict) -> PageSpec:
        kind, ref = item["kind"], item["ref_id"]
        spec = self.spec
        sel = self.vocab.settings["selection"]

        if kind == "action":
            return self._do_action(ref)
        if kind == "category":
            return PageSpec(f"phrases:{ref}", parent=spec)
        if kind == "word_group":
            return PageSpec(f"words:{ref}", parent=builder_spec())
        if kind in ("word", "prediction"):
            if self.vocab.get(ref) is None:
                return spec
            self.sentence.add(ref)
            self._emit_sentence()
            if spec.kind == "words" and sel.get("return_to_builder_after_word", True):
                return builder_spec()
            return spec
        if kind == "phrase_prediction":
            p = self.vocab.get(ref)
            toks = (p or {}).get("tokens") or []
            n = len(self.sentence.tokens)
            if toks[:n] == self.sentence.tokens and len(toks) > n:
                self.sentence.add_many(toks[n:])
            self._emit_sentence()
            return spec
        if kind == "phrase":
            target = self._phrase_target(ref)
            if target is None:
                return spec
            if spec.kind == "emergency":
                self.speak(target["text"], target["speech"], "emergency", target["ref_id"],
                           target["tokens"])
                return spec
            if sel.get("confirm_before_speak", True):
                return PageSpec("confirm", parent=spec, target=target)
            self.speak(target["text"], target["speech"], target["source"], target["ref_id"],
                       target["tokens"])
            return spec
        log.warning("unknown item kind %s", kind)
        return spec

    def _phrase_target(self, ref: str) -> Optional[dict]:
        if ref.startswith("h."):
            h = self.vocab.history_entry(ref)
            if h is None:
                return None
            return {"source": "history", "ref_id": h.get("ref_id") or ref, "text": h["text"],
                    "speech": h["text"], "tokens": h.get("tokens")}
        p = self.vocab.get(ref)
        if p is None:
            return None
        return {"source": "saved" if ref.startswith("s.") else "phrase", "ref_id": ref,
                "text": p["text"], "speech": p.get("speech") or p["text"],
                "tokens": p.get("tokens")}

    def _do_action(self, ref: str) -> PageSpec:
        spec = self.spec
        if ref in ("act.back", "act.cancel"):
            return self._parent()
        if ref == "act.home":
            return home_spec()
        if ref == "act.builder":
            return builder_spec()
        if ref == "act.saved":
            return PageSpec("saved", parent=home_spec())
        if ref == "act.history":
            return PageSpec("history", parent=home_spec())
        if ref == "act.emergency":
            if not self.emergency_active:
                self.emergency_active = True
                self.emit("emergency", {"active": True, "source": "ui"})
                self._emit_status()
            return self._emergency_spec()
        if ref == "act.emergency_clear":
            self._send(P.EmergencyClear())
            self._set_emergency_cleared()
            return self._parent()
        if ref == "act.speak":
            self.speak_sentence()
            return spec
        if ref in ("act.undo", "act.delete_word", "act.clear"):
            op = {"act.undo": self.sentence.undo, "act.delete_word": self.sentence.delete_last,
                  "act.clear": self.sentence.clear}[ref]
            if op():
                self._emit_sentence()
            return spec
        if ref == "act.save_phrase":
            self.save_current_phrase()
            return spec
        if ref == "act.confirm_speak":
            t = spec.target or {}
            if t:
                self.speak(t["text"], t["speech"], t["source"], t["ref_id"], t.get("tokens"))
            return self._parent()
        if ref == "act.add_to_sentence":
            toks = [x for x in ((spec.target or {}).get("tokens") or []) if self.vocab.get(x)]
            if self.sentence.add_many(toks):
                self._emit_sentence()
            return builder_spec()
        log.warning("unknown action %s", ref)
        return spec

    def _emergency_spec(self) -> PageSpec:
        parent = self.spec if self.spec.kind != "emergency" else self.spec.parent
        if parent is not None and parent.kind == "confirm":
            parent = parent.parent
        return PageSpec("emergency", parent=parent or home_spec())

    def raise_emergency(self, source: str) -> None:
        """EMERGENCY(1) from the FPGA (very long press or BTNR)."""
        self.emergency_active = True
        self.emit("emergency", {"active": True, "source": source})
        self._emit_status()
        if self.vocab.settings.get("emergency", {}).get("hold_speaks"):
            p = self.vocab.get(EMERGENCY_HOLD_PHRASE)
            if p is not None:
                self.speak(p["text"], p.get("speech") or p["text"], "emergency", p["id"],
                           p.get("tokens"))
        self.show(self._emergency_spec())

    def _set_emergency_cleared(self) -> None:
        if self.emergency_active:
            self.emergency_active = False
            self.emit("emergency", {"active": False, "source": "cleared"})
            self._emit_status()

    # ============================================================= speech
    def speak(self, text: str, speech_text: str, source: str, ref_id: Optional[str],
              tokens: Optional[list[str]] = None) -> None:
        """Exactly one utterance; history and learning are consent-gated."""
        if self.vocab.settings.get("voice", {}).get("enabled", True):
            try:
                self.speech.speak(speech_text)
            except Exception:
                log.exception("speech failed")
        else:
            log.info("voice disabled; not speaking: %s", text)
        history_id = None
        if source != "test":
            entry = self.vocab.add_history(text, source, ref_id, tokens)
            if entry is not None:
                history_id = entry["id"]
        if source == "sentence" and tokens and self.vocab.consent.get("learn_from_history"):
            model = self.prediction.update_user_model(self.vocab.user_model, tokens)
            self.vocab.save_user_model(model)
        self.emit("spoken", {"text": text, "source": source, "ref_id": ref_id,
                             "history_id": history_id})
        if history_id is not None:
            self.emit("history", self.vocab.history_event())

    def speak_sentence(self) -> bool:
        if self.sentence.empty:
            return False
        toks = [self._token_obj(t) for t in self.sentence.tokens]
        self.speak(grammar.display_text(toks), grammar.display_text(toks, field="speech"),
                   "sentence", None, list(self.sentence.tokens))
        return True

    def save_current_phrase(self) -> Optional[str]:
        if self.sentence.empty:
            return None
        toks = [self._token_obj(t) for t in self.sentence.tokens]
        pid = self.vocab.phrase_add(grammar.display_text(toks), None,
                                    tokens=list(self.sentence.tokens))
        self.emit("vocabulary", self.vocab.vocabulary_event())
        return pid

    # ============================================================ commands
    def handle_command(self, name: str, args: dict) -> Any:
        """Run a UI command. Returns ``result``; raises CommandError."""
        fn = getattr(self, "cmd_" + str(name), None)
        if fn is None:
            raise CommandError("unknown_command", f"unknown command: {name!r}")
        try:
            return fn(args)
        except (VocabError, SET.SettingsError, ValueError, KeyError) as exc:
            msg = exc.args[0] if exc.args else str(exc)
            raise CommandError("invalid", str(msg)) from exc

    def _require_sim(self) -> None:
        if self.mode != "simulation":
            raise CommandError("not_in_simulation",
                               "this command only works in simulation mode")

    def cmd_sim_switch(self, a: dict) -> None:
        self._require_sim()
        action = a.get("action")
        mock = self.link.mock  # type: ignore[attr-defined]
        if action == "down":
            mock.switch_down()
        elif action == "up":
            mock.switch_up()
        else:
            raise CommandError("invalid", 'action must be "down" or "up"')

    def cmd_sim_button(self, a: dict) -> None:
        """Press a simulated Nexys A7 board button (protocol §3.2)."""
        self._require_sim()
        button = a.get("button")
        if button not in ("up", "down", "select", "back", "emergency"):
            raise CommandError("invalid",
                               'button must be "up", "down", "select", "back" or "emergency"')
        self.link.mock.press_button(button)  # type: ignore[attr-defined]

    def cmd_sim_select(self, a: dict) -> None:
        self._require_sim()
        idx = a.get("index")
        if item_at(self.page or {}, idx) is None:
            raise CommandError("invalid", f"no item with index {idx!r} on this page")
        self.do_select(idx)

    def cmd_get_state(self, a: dict) -> None:
        return None  # the server re-sends the snapshot

    def cmd_settings_update(self, a: dict) -> dict:
        new = SET.merge(self.vocab.settings, a.get("patch"))
        SET.validate(new)
        old = self.vocab.settings
        self.vocab.profile["settings"] = new
        self.vocab.save_profile()
        if new["scanning"] != old["scanning"]:
            self._send_settings()
        if new["voice"] != old["voice"]:
            self._apply_voice()
        self.emit("settings", self.vocab.settings_event())
        self._emit_status()
        if new["selection"] != old["selection"]:
            self.emit("suggestions", self.suggestions_payload())
            self.refresh()
        return copy.deepcopy(new)

    def cmd_consent_update(self, a: dict) -> dict:
        self.vocab.set_consent(a.get("store_history"), a.get("learn_from_history"))
        self.emit("settings", self.vocab.settings_event())
        self._emit_sentence()  # suggestions may change (user model on/off)
        return dict(self.vocab.consent)

    def _after_vocab_change(self) -> None:
        self.emit("vocabulary", self.vocab.vocabulary_event())
        self._emit_sentence()
        self.refresh()

    def cmd_vocab_add(self, a: dict) -> dict:
        new_id = self.vocab.vocab_add(a.get("item"))
        self._after_vocab_change()
        return {"id": new_id}

    def cmd_vocab_update(self, a: dict) -> dict:
        self.vocab.vocab_update(a.get("id"), a.get("changes"))
        self._after_vocab_change()
        return {"id": a.get("id")}

    def cmd_vocab_set_hidden(self, a: dict) -> dict:
        self.vocab.set_hidden(a.get("id"), a.get("hidden"))
        self._after_vocab_change()
        return {"id": a.get("id"), "hidden": a.get("hidden")}

    def cmd_vocab_delete(self, a: dict) -> dict:
        self.vocab.vocab_delete(a.get("id"))
        self._after_vocab_change()
        return {"id": a.get("id")}

    def cmd_category_add(self, a: dict) -> dict:
        new_id = self.vocab.category_add(a.get("label"), a.get("kind"), a.get("icon"),
                                         a.get("color"))
        self.emit("settings", self.vocab.settings_event())
        self._after_vocab_change()
        return {"id": new_id}

    def cmd_category_reorder(self, a: dict) -> None:
        self.vocab.category_reorder(a.get("kind"), a.get("order"))
        self.emit("settings", self.vocab.settings_event())
        self._after_vocab_change()

    def cmd_category_set_hidden(self, a: dict) -> None:
        self.vocab.category_set_hidden(a.get("id"), a.get("hidden"))
        self._after_vocab_change()

    def cmd_phrase_add(self, a: dict) -> dict:
        pid = self.vocab.phrase_add(a.get("text"), a.get("category"))
        self._after_vocab_change()
        return {"id": pid, "tokens": self.vocab.get(pid).get("tokens")}

    def cmd_phrase_save_current(self, a: dict) -> dict:
        pid = self.save_current_phrase()
        if pid is None:
            raise CommandError("invalid", "the sentence is empty")
        self.refresh()
        return {"id": pid}

    def cmd_phrase_delete(self, a: dict) -> None:
        self.vocab.phrase_delete(a.get("id"))
        self._after_vocab_change()

    def cmd_history_clear(self, a: dict) -> None:
        self.vocab.clear_history()
        self.emit("history", self.vocab.history_event())
        self.refresh()

    def cmd_speak_test(self, a: dict) -> dict:
        text = a.get("text") or "This is a voice test."
        if not isinstance(text, str) or len(text) > 500:
            raise CommandError("invalid", "text must be a string (max 500 characters)")
        self.speak(text, text, "test", None, None)
        return {"spoken": text}

    def cmd_emergency_clear(self, a: dict) -> None:
        self._send(P.EmergencyClear())
        self._set_emergency_cleared()

    def cmd_profile_select(self, a: dict) -> dict:
        pid = a.get("id")
        if not isinstance(pid, str) or not self.store.exists(pid):
            raise CommandError("invalid", f"unknown profile: {pid!r}")
        self._load_profile(pid)
        self._send_settings()
        self.show(home_spec())
        for t, p in self.snapshot():
            if t != "page":
                self.emit(t, p)
        return {"active": pid}

    def cmd_profile_create(self, a: dict) -> dict:
        copy_from = a.get("copy_from")
        if copy_from is not None and (not isinstance(copy_from, str)
                                      or not self.store.exists(copy_from)):
            raise CommandError("invalid", f"unknown profile to copy: {copy_from!r}")
        pid = self.store.create_profile(a.get("display_name"), copy_from)
        self.emit("profiles", self.profiles_payload())
        return {"id": pid}
