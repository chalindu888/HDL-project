"""Shared test fixtures. Tests need no hardware, no speech engine, no model."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from intellicomm_backend import protocol as P  # noqa: E402
from intellicomm_backend.controller import Controller  # noqa: E402
from intellicomm_backend.link import SimLink  # noqa: E402
from intellicomm_backend.prediction import Suggestion  # noqa: E402
from intellicomm_backend.storage import ProfileStore  # noqa: E402


class FakeSpeech:
    available = True

    def __init__(self):
        self.calls: list[str] = []

    def speak(self, text):
        self.calls.append(text)
        return True

    def configure(self, rate=None, volume=None, voice_id=None):
        pass

    def close(self):
        pass


class FakePredictor:
    """Deterministic stand-in for intellicomm_ml.predictor.NgramPredictor."""

    name = "fake"
    synthetic_training_data = True

    def __init__(self):
        self.predict_calls = []
        self.user_models_seen = []
        self.update_calls = []

    def predict(self, context, k=3, candidates=None, user_model=None):
        self.predict_calls.append(list(context))
        self.user_models_seen.append(user_model)
        ids = sorted(candidates or [])[: k + 1]
        ids = [i for i in ids if i != context[-1]][:k]
        return [Suggestion(i, 1.0 / max(1, len(ids)), "unigram") for i in ids]

    def suggest_phrases(self, context, phrases, k=2):
        n = len(context)
        hits = [p for p in phrases if p["tokens"][:n] == list(context) and len(p["tokens"]) > n]
        return [Suggestion(p["id"], 0.5, "phrase") for p in hits[:k]]

    @staticmethod
    def empty_user_model():
        return {"counts": {}}

    def update_user_model(self, user_model, tokens):
        self.update_calls.append(list(tokens))
        counts = dict(user_model.get("counts", {}))
        for t in tokens:
            counts[t] = counts.get(t, 0) + 1
        return {"counts": counts}


class Sim:
    """Controller + mock FPGA driven by an injected clock (10 ms steps)."""

    # Explicit fast timing: v3 defaults (30 s) would make scan-based tests slow.
    FAST = {"scan_period_ms": 1500, "first_item_dwell_ms": 2200, "auto_advance": True}

    def __init__(self, data_dir, profile="sample", predictor=None, scanning=None):
        self.events: list[tuple[str, dict]] = []
        self.speech = FakeSpeech()
        self.predictor = predictor or FakePredictor()
        self.link = SimLink()
        self.mock = self.link.mock
        self.t = 0.0
        self.c = Controller(ProfileStore(data_dir), profile, self.link, self.speech,
                            self.predictor, emit=lambda t, p: self.events.append((t, p)),
                            clock=lambda: self.t)
        self.c.tick(self.t)
        self.c.handle_command("settings_update",
                              {"patch": {"scanning": dict(self.FAST, **(scanning or {}))}})
        self.c.start()
        self.link.pump()
        self.events.clear()

    # time --------------------------------------------------------------
    def advance(self, ms: int) -> None:
        for _ in range(ms // 10):
            self.mock.advance(10)
            self.t += 0.01
            self.c.tick(self.t)
            self.link.pump()

    def press(self, ms: int = 150) -> None:
        self.mock.switch_down()
        self.link.pump()
        self.advance(ms)
        self.mock.switch_up()
        self.link.pump()

    def wait_cursor(self, level: str, index: int, limit_ms: int = 120_000) -> None:
        waited = 0
        while not (self.c.cursor and self.c.cursor["token"] == self.c.token
                   and self.c.cursor["level"] == level and self.c.cursor["index"] == index):
            self.advance(10)
            waited += 10
            assert waited < limit_ms, f"cursor never reached {level} {index}"

    # navigation ----------------------------------------------------------
    def index_of(self, ref_id: str, kind: str | None = None) -> int:
        for it in self.c.page["items"]:
            if it["ref_id"] == ref_id and (kind is None or it["kind"] == kind):
                return it["index"]
        raise AssertionError(f"{ref_id} not on page {self.c.page['page_id']}")

    def select(self, ref_id: str, kind: str | None = None) -> None:
        """Scan to ``ref_id`` with real switch presses and select it."""
        idx = self.index_of(ref_id, kind)
        groups = self.c.page["groups"]
        token = self.c.token
        if len(groups) >= 2:
            g = next(n for n, gr in enumerate(groups)
                     if gr["start"] <= idx < gr["start"] + gr["length"])
            self.wait_cursor("group", g)
            self.press()
            if groups[g]["length"] == 1:
                assert self.c.token != token, "1-item group did not select"
                return
        self.wait_cursor("item", idx)
        self.press()
        assert self.c.token != token, "SELECT did not produce a new page"

    def button(self, name: str) -> None:
        """Press a simulated board button through the real command path."""
        self.c.handle_command("sim_button", {"button": name})
        self.link.pump()

    def button_to(self, level: str, index: int) -> None:
        """Press BTND until the cursor is on (level, index)."""
        for _ in range(300):
            cur = self.c.cursor
            if cur and cur["token"] == self.c.token and cur["level"] == level \
                    and cur["index"] == index:
                return
            self.button("down")
        raise AssertionError(f"BTND never reached {level} {index}")

    def select_with_buttons(self, ref_id: str, kind: str | None = None) -> None:
        """Reach ``ref_id`` with BTND only and select it with BTNC."""
        idx = self.index_of(ref_id, kind)
        groups = self.c.page["groups"]
        token = self.c.token
        if len(groups) >= 2:
            g = next(n for n, gr in enumerate(groups)
                     if gr["start"] <= idx < gr["start"] + gr["length"])
            self.button_to("group", g)
            self.button("select")
            if groups[g]["length"] == 1:
                assert self.c.token != token, "1-item group did not select"
                return
        self.button_to("item", idx)
        self.button("select")
        assert self.c.token != token, "BTNC did not produce a new page"

    def types(self, name: str) -> list[dict]:
        return [p for t, p in self.events if t == name]


@pytest.fixture
def sim(tmp_path):
    return Sim(tmp_path)


@pytest.fixture
def store(tmp_path):
    return ProfileStore(tmp_path)


def frames_of(data: bytes):
    return P.FrameParser(P.ALL_TYPES).feed(data)
