"""v3 behaviour: board buttons, optional auto-advance, show_suggestions."""

import json

import pytest

from conftest import FakePredictor, FakeSpeech, Sim
from intellicomm_backend import protocol as P
from intellicomm_backend.controller import CommandError, Controller
from intellicomm_backend.storage import ProfileStore
from intellicomm_backend.vocabulary import Vocabulary
from test_controller import TARGET, HwLink


def test_sentence_with_only_board_buttons_and_auto_advance_off(tmp_path):
    sim = Sim(tmp_path, scanning={"auto_advance": False})
    assert sim.mock.scan_period == 0
    # Time alone never moves the highlight.
    cur = dict(sim.c.cursor)
    sim.advance(60_000)
    assert sim.c.cursor == cur and sim.types("cursor") == []
    sim.select_with_buttons("act.builder")
    for word, wg in TARGET:
        sim.select_with_buttons(wg, "word_group")
        assert sim.c.page["page_id"] == f"words:{wg}"
        sim.select_with_buttons(word, "word")
        assert sim.c.page["page_id"] == "builder"
    assert sim.c.sentence.tokens == [w for w, _ in TARGET]
    assert sim.speech.calls == []
    sim.select_with_buttons("act.speak")
    assert sim.speech.calls == ["I want to talk about my idea."]
    assert len(sim.types("spoken")) == 1
    assert sim.types("switch") == []  # no external switch was used
    assert sim.mock.frames_sent and not any(
        isinstance(f, P.Select) and f.source == 0 for f in sim.mock.frames_sent)


def test_btnl_back_and_btnr_emergency(sim):
    sim.select_with_buttons("act.saved")
    assert sim.c.page["page_id"] == "saved"
    sim.button("back")
    assert sim.c.page["page_id"] == "home"
    sim.button("emergency")
    assert sim.c.page["page_id"] == "emergency"
    assert sim.types("emergency")[-1] == {"active": True, "source": "button"}
    assert sim.speech.calls == [sim.c.vocab.get("p.i_need_help_now")["speech"]]


def test_sim_button_validation_and_hardware_rejection(sim, tmp_path):
    with pytest.raises(CommandError):
        sim.c.handle_command("sim_button", {"button": "left"})
    c = Controller(ProfileStore(tmp_path / "hw"), "sample", HwLink(), FakeSpeech(),
                   FakePredictor())
    c.start()
    with pytest.raises(CommandError) as e:
        c.handle_command("sim_button", {"button": "down"})
    assert e.value.code == "not_in_simulation"


def test_auto_advance_toggle_sends_set_scan_zero_and_back(sim):
    sim.c.handle_command("settings_update", {"patch": {"scanning": {"auto_advance": False}}})
    sim.link.pump()
    assert sim.mock.scan_period == 0
    sim.c.handle_command("settings_update", {"patch": {"scanning": {"auto_advance": True}}})
    sim.link.pump()
    assert sim.mock.scan_period == 15


def test_hardware_frames_for_v3_settings(tmp_path):
    link = HwLink()
    c = Controller(ProfileStore(tmp_path), "sample", link, FakeSpeech(), FakePredictor())
    c.start()
    sent = {type(f): f for f in link.sent}
    assert sent[P.SetScan] == P.SetScan(300, 3)  # sample profile: 30 s
    assert sent[P.SetScan].to_bytes() == bytes.fromhex("A5 84 01 2C 03 AA")
    assert sent[P.SetDwell] == P.SetDwell(300)
    link.sent.clear()
    c.handle_command("settings_update", {"patch": {"scanning": {
        "auto_advance": False, "first_item_dwell_ms": 45000}}})
    assert P.SetScan(0, 3) in link.sent and P.SetDwell(450) in link.sent


@pytest.mark.parametrize("patch,ok", [
    ({"scan_period_ms": 500}, True), ({"scan_period_ms": 30000}, True),
    ({"scan_period_ms": 400}, False), ({"scan_period_ms": 30100}, False),
    ({"first_item_dwell_ms": 500}, True), ({"first_item_dwell_ms": 45000}, True),
    ({"first_item_dwell_ms": 45100}, False), ({"first_item_dwell_ms": 400}, False),
    ({"auto_advance": "no"}, False), ({"auto_advance": False}, True),
])
def test_scanning_ranges(sim, patch, ok):
    if ok:
        sim.c.handle_command("settings_update", {"patch": {"scanning": patch}})
    else:
        with pytest.raises(CommandError):
            sim.c.handle_command("settings_update", {"patch": {"scanning": patch}})


def test_show_suggestions_off(sim):
    sim.c.sentence.add("w.i")
    sim.c.handle_command("settings_update", {"patch": {"selection": {"show_suggestions": False}}})
    sug = sim.types("suggestions")[-1]
    assert sug["words"] == [] and sug["phrases"] == [] and "model" in sug
    sim.select("act.builder")
    page = sim.c.page
    assert "Suggestions" not in [g["label"] for g in page["groups"]]
    assert not [it for it in page["items"] if it["kind"] in ("prediction", "phrase_prediction")]
    sim.select("wg.verbs", "word_group")
    assert not [it for it in sim.c.page["items"] if it["kind"] == "prediction"]
    assert sim.c.suggestions_payload()["words"] == []
    sim.c.handle_command("settings_update", {"patch": {"selection": {"show_suggestions": True}}})
    assert sim.c.suggestions_payload()["words"]


def test_old_profile_copy_gets_new_keys(tmp_path):
    store = ProfileStore(tmp_path)
    d = store.profile_dir("sample")
    prof = json.loads((d / "profile.json").read_text(encoding="utf-8"))
    del prof["settings"]["scanning"]["auto_advance"]
    del prof["settings"]["selection"]["show_suggestions"]
    prof["settings"]["scanning"]["scan_period_ms"] = 1500  # a v2-era copy
    (d / "profile.json").write_text(json.dumps(prof), encoding="utf-8")
    v = Vocabulary(store, "sample")
    assert v.settings["scanning"]["auto_advance"] is True
    assert v.settings["selection"]["show_suggestions"] is True
    assert v.settings["scanning"]["scan_period_ms"] == 1500  # existing values kept
