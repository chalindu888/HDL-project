"""Controller end-to-end in simulation: real mock scan engine, injected clock."""

import pytest

from conftest import FakePredictor, FakeSpeech, Sim
from intellicomm_backend import protocol as P
from intellicomm_backend.controller import CommandError, Controller
from intellicomm_backend.link import Link
from intellicomm_backend.storage import ProfileStore

TARGET = [("w.i", "wg.pronouns"), ("w.want", "wg.verbs"), ("w.to", "wg.little"),
          ("w.talk", "wg.verbs"), ("w.about", "wg.little"), ("w.my", "wg.pronouns"),
          ("w.idea", "wg.things")]


def build_target_sentence(sim: Sim) -> None:
    sim.select("act.builder")
    assert sim.c.page["page_id"] == "builder"
    for word, wg in TARGET:
        sim.select(wg, "word_group")
        assert sim.c.page["page_id"] == f"words:{wg}"
        sim.select(word, "word")
        assert sim.c.page["page_id"] == "builder"  # return_to_builder_after_word


def test_build_sentence_with_switch_and_speak_once(sim):
    build_target_sentence(sim)
    assert sim.c.sentence.tokens == [w for w, _ in TARGET]
    sent = sim.types("sentence")[-1]
    assert sent["raw_text"] == "I want to talk about my idea"
    assert sent["display_text"] == "I want to talk about my idea."
    assert sim.speech.calls == []  # nothing spoken while building, no auto-insert
    sim.select("act.speak")
    assert sim.speech.calls == ["I want to talk about my idea."]
    spoken = sim.types("spoken")
    assert len(spoken) == 1 and spoken[0]["source"] == "sentence"
    assert spoken[0]["history_id"] is not None  # sample profile stores history
    # Learning is off by default: no user-model update, none passed to predictor
    assert sim.predictor.update_calls == []
    assert all(um is None for um in sim.predictor.user_models_seen)
    # Every SELECT produced a fresh page token, and stale frames are dropped.
    tokens = [p["token"] for p in sim.types("page")]
    assert len(tokens) == len(set(tokens)) or len(tokens) > 255


def test_predictions_are_not_auto_inserted(sim):
    sim.select("act.builder")
    before = list(sim.c.sentence.tokens)
    sim.advance(20_000)  # scan around for a while without pressing
    assert sim.c.sentence.tokens == before
    assert sim.speech.calls == []


def test_prediction_selection_appends(sim):
    sim.select("act.builder")
    pred = next(it for it in sim.c.page["items"] if it["kind"] == "prediction")
    sim.select(pred["ref_id"], "prediction")
    assert sim.c.sentence.tokens == [pred["ref_id"]]


def test_stale_select_dropped(sim):
    tok = sim.c.token
    n_pages = len(sim.types("page"))
    sim.c.handle_frame(P.Select((tok - 1) % 256, 0, 0))
    assert len(sim.types("page")) == n_pages
    assert sim.c.stale_dropped == 1
    sim.c.handle_frame(P.Cursor((tok + 5) % 256, 1, 3))
    assert sim.c.stale_dropped == 2


def test_back_on_home_sends_new_page(sim):
    tok = sim.c.token
    sim.press(1200)  # long press at GROUP level on home -> BACK
    assert sim.c.page["page_id"] == "home"
    assert sim.c.token == (tok + 1) % 256


def test_long_press_goes_to_parent(sim):
    sim.select("act.saved")
    assert sim.c.page["page_id"] == "saved"
    sim.wait_cursor("group", 0)
    sim.press(1200)
    assert sim.c.page["page_id"] == "home"


def test_phrase_confirm_flow(sim):
    sim.select("cat.needs", "category")
    assert sim.c.page["page_id"] == "phrases:cat.needs"
    sim.select("p.i_need_water", "phrase")
    assert sim.c.page["page_id"] == "confirm"
    assert sim.speech.calls == []
    sim.select("act.confirm_speak")
    assert sim.speech.calls == ["I need water."]
    assert sim.c.page["page_id"] == "phrases:cat.needs"
    assert sim.types("spoken")[-1]["source"] == "phrase"
    # Add to sentence from the confirm page
    sim.select("p.i_need_water", "phrase")
    sim.select("act.add_to_sentence")
    assert sim.c.page["page_id"] == "builder"
    assert sim.c.sentence.tokens == ["w.i", "w.need", "w.water"]
    assert sim.speech.calls == ["I need water."]


def test_emergency_hold_flow(sim):
    help_now = sim.c.vocab.get("p.i_need_help_now")["speech"]
    help_ = sim.c.vocab.get("p.help")["speech"]
    sim.mock.switch_down()
    sim.advance(3000)
    assert sim.c.page["page_id"] == "emergency"
    assert sim.types("emergency") == [{"active": True, "source": "switch"}]
    assert sim.speech.calls == [help_now]
    assert sim.types("spoken")[-1]["source"] == "emergency"
    sim.advance(1000)
    sim.mock.switch_up()
    sim.link.pump()
    assert sim.speech.calls == [help_now]  # once
    # Emergency-page phrase is spoken immediately (no confirm)
    sim.select("p.help", "phrase")
    assert sim.speech.calls == [help_now, help_]
    assert sim.c.page["page_id"] == "emergency"
    # Clear emergency
    sim.select("act.emergency_clear")
    assert sim.types("emergency")[-1] == {"active": False, "source": "cleared"}
    assert not sim.mock.emergency
    assert sim.c.page["page_id"] == "home"
    assert sim.c.status_payload()["emergency_active"] is False


def test_emergency_hold_speech_can_be_disabled(sim):
    sim.c.handle_command("settings_update", {"patch": {"emergency": {"hold_speaks": False}}})
    sim.link.pump()
    sim.mock.switch_down()
    sim.advance(3000)
    assert sim.c.page["page_id"] == "emergency"
    assert sim.speech.calls == []


def test_idle_returns_to_parent(sim):
    sim.c.handle_command("settings_update", {"patch": {"scanning": {
        "scan_period_ms": 500, "first_item_dwell_ms": 500, "max_loops": 1}}})
    sim.link.pump()
    sim.select("cat.needs", "category")
    assert sim.c.page["page_id"] == "phrases:cat.needs"
    sim.advance(30_000)
    assert sim.c.page["page_id"] == "home"  # IDLE on a phrase page -> parent
    n = len(sim.types("page"))
    sim.advance(30_000)
    assert len(sim.types("page")) == n  # IDLE on home does nothing


def test_consent_gating_history_and_learning(tmp_path):
    sim = Sim(tmp_path)
    sim.c.handle_command("consent_update", {"store_history": False})
    sim.c.sentence.add("w.hello")
    sim.c.speak_sentence()
    assert sim.types("spoken")[-1]["history_id"] is None
    assert sim.c.vocab.history == []
    assert sim.predictor.update_calls == []
    sim.c.handle_command("consent_update", {"learn_from_history": True})
    sim.c.speak_sentence()
    assert sim.predictor.update_calls == [["w.hello"]]
    assert (tmp_path / "profiles" / "sample" / "user_model.json").is_file()
    sim.c._word_suggestions(None, 4)
    assert sim.predictor.user_models_seen[-1] == {"counts": {"w.hello": 1}}


def test_legacy_speak(sim):
    sim.mock.legacy_speak(6)
    sim.link.pump()
    assert sim.speech.calls == ["I need water."]
    assert sim.types("spoken")[-1]["source"] == "legacy"


def test_sim_select_and_switch_commands(sim):
    idx = sim.index_of("act.builder")
    sim.c.handle_command("sim_select", {"index": idx})
    sim.link.pump()
    assert sim.c.page["page_id"] == "builder"
    sim.c.handle_command("sim_switch", {"action": "down"})
    sim.link.pump()
    assert sim.types("switch")[-1]["event"] == "down"
    sim.c.handle_command("sim_switch", {"action": "up"})
    with pytest.raises(CommandError):
        sim.c.handle_command("sim_select", {"index": 999})


def test_settings_update_sends_frames_and_validates(sim):
    with pytest.raises(CommandError):
        sim.c.handle_command("settings_update", {"patch": {"scanning": {"max_loops": 12}}})
    with pytest.raises(CommandError):
        sim.c.handle_command("settings_update", {"patch": {"bogus": 1}})
    sim.c.handle_command("settings_update", {"patch": {"scanning": {"scan_period_ms": 800}}})
    sim.link.pump()
    assert sim.mock.scan_period == 8


def test_profile_switch(sim):
    res = sim.c.handle_command("profile_create", {"display_name": "Kim", "copy_from": "sample"})
    sim.c.handle_command("profile_select", {"id": res["id"]})
    assert sim.c.vocab.profile_id == "kim"
    assert sim.c.page["page_id"] == "home"


class HwLink(Link):
    mode = "hardware"

    def __init__(self):
        super().__init__()
        self.sent = []
        self.connected = True
        self.port = "COM9"

    def send(self, frame):
        self.sent.append(frame)


def test_hardware_mode_rejects_sim_commands_and_never_moves_cursor(tmp_path):
    link = HwLink()
    events = []
    c = Controller(ProfileStore(tmp_path), "sample", link, FakeSpeech(), FakePredictor(),
                   emit=lambda t, p: events.append((t, p)), clock=lambda: 0.0)
    c.start()
    for cmd, args in (("sim_switch", {"action": "down"}), ("sim_select", {"index": 0})):
        with pytest.raises(CommandError) as e:
            c.handle_command(cmd, args)
        assert e.value.code == "not_in_simulation"
    names = {f.NAME for f in link.sent}
    assert names <= {"SET_SCAN", "SET_DWELL", "SET_PRESS", "SET_GROUP", "SET_PAGE", "PING"}
    # protocol version check
    c.handle_frame(P.Heartbeat(2, 1, 15))  # a v2 bitstream
    assert any(t == "error" and p["code"] == "protocol_mismatch" for t, p in events)
    n = len(link.sent)
    c.show(c.spec)
    assert len(link.sent) == n  # nothing sent to a v3 FPGA
    c.handle_frame(P.Heartbeat(3, 1, 15))
    assert c.status_payload()["protocol_version"] == 3
    # serial loss
    c.on_connection(False)
    assert c.status_payload()["fpga_connected"] is False
    assert any(t == "error" and p["code"] == "serial_lost" for t, p in events)


def test_bad_frames_counted(sim):
    sim.mock.outbox.append(b"\xA5\x02\x00\x00\x00\x07garbage")
    sim.link.pump()
    assert sim.c.bad_frames >= 1
    assert any(p["code"] == "bad_frame" for p in sim.types("error"))
