import json

import pytest

from intellicomm_backend.paths import SHARED_PROFILES_DIR
from intellicomm_backend.storage import ProfileStore, atomic_write_json, read_json
from intellicomm_backend.vocabulary import Vocabulary, VocabError


def test_copy_on_first_use_and_shared_untouched(tmp_path):
    before = (SHARED_PROFILES_DIR / "sample" / "profile.json").read_bytes()
    store = ProfileStore(tmp_path)
    v = Vocabulary(store, "sample")
    assert (tmp_path / "profiles" / "sample" / "profile.json").is_file()
    v.set_hidden("w.want", True)
    assert (SHARED_PROFILES_DIR / "sample" / "profile.json").read_bytes() == before


def test_vocab_crud_persists_across_reload(tmp_path):
    store = ProfileStore(tmp_path)
    v = Vocabulary(store, "sample")
    nid = v.vocab_add({"text": "Rex", "type": "name", "category": "wg.people"})
    assert nid == "u.rex"
    nid2 = v.vocab_add({"text": "Rex", "type": "name", "category": "wg.people"})
    assert nid2 == "u.rex_2"
    v.vocab_update(nid, {"text": "Rex the dog", "priority": 95})
    assert v.get(nid)["text"] == "Rex the dog"  # id unchanged
    v.vocab_update("w.want", {"icon": "X", "priority": 10})  # built-in override
    v.set_hidden("w.go", True)
    v.vocab_delete(nid2)
    cid = v.category_add("Football", "phrases", "⚽", "#112233")
    pid = v.phrase_add("I want to go home", "cat.needs")

    v2 = Vocabulary(ProfileStore(tmp_path), "sample")
    assert v2.get("u.rex")["text"] == "Rex the dog" and v2.get("u.rex")["priority"] == 95
    assert v2.get("u.rex_2") is None
    assert v2.get("w.want")["icon"] == "X" and v2.get("w.want")["id"] == "w.want"
    assert v2.is_hidden("w.go")
    assert cid == "ucat.football" and v2.get(cid)["label"] == "Football"
    assert v2.profile["category_order"][-1] == cid
    assert v2.get(pid)["tokens"] == ["w.i", "w.want", "w.to", "w.go", "w.home"]
    assert pid.startswith("s.")


def test_validation_errors(tmp_path):
    v = Vocabulary(ProfileStore(tmp_path), "sample")
    with pytest.raises(VocabError):
        v.vocab_add({"text": "", "type": "noun", "category": "wg.people"})
    with pytest.raises(VocabError):
        v.vocab_add({"text": "x", "type": "spaceship", "category": "wg.people"})
    with pytest.raises(VocabError):
        v.vocab_add({"text": "x", "type": "noun", "category": "wg.nope"})
    with pytest.raises(VocabError):
        v.vocab_update("w.want", {"id": "w.wish"})  # ids never change
    with pytest.raises(VocabError):
        v.vocab_delete("w.want")  # built-in
    with pytest.raises(VocabError):
        v.phrase_delete("p.i_need_water")
    with pytest.raises(VocabError):
        v.set_hidden("w.nope", True)
    with pytest.raises(VocabError):
        v.category_reorder("phrases", ["cat.nope"])


def test_hide_built_in_phrase_and_category(tmp_path):
    v = Vocabulary(ProfileStore(tmp_path), "sample")
    v.set_hidden("p.i_need_water", True)
    assert "p.i_need_water" not in [p["id"] for p in v.phrases_in_category("cat.needs")]
    v.category_set_hidden("cat.learning", True)
    assert "cat.learning" not in [c["id"] for c in v.ordered_categories()]
    assert v.get("cat.learning")["hidden"]
    v.category_set_hidden("cat.learning", False)
    assert not v.is_hidden("cat.learning")


def test_tokenize(tmp_path):
    v = Vocabulary(ProfileStore(tmp_path), "sample")
    assert v.tokenize("Can you help me?")[:1] == ["w.can_you"]
    assert v.tokenize("I want to play chess with Sam.") == \
        ["w.i", "w.want", "w.to", "w.play", "u.chess", "w.with", "u.sam"]
    assert v.tokenize("xyzzy plugh") is None


def test_history_consent_gating(tmp_path):
    v = Vocabulary(ProfileStore(tmp_path), "sample")
    assert v.add_history("Hi.", "phrase", "p.hello", None) is not None
    v.set_consent(store_history=False)
    assert v.add_history("Hi.", "phrase", "p.hello", None) is None
    v2 = Vocabulary(ProfileStore(tmp_path), "sample")
    assert len(v2.history) == 1 and v2.history[0]["id"] == "h.1"
    assert v2.consent["store_history"] is False
    v2.clear_history()
    assert Vocabulary(ProfileStore(tmp_path), "sample").history == []


def test_profiles_create_and_list(tmp_path):
    store = ProfileStore(tmp_path)
    Vocabulary(store, "sample").add_history("Hi.", "phrase", None, None)
    pid = store.create_profile("Jo Smith", copy_from="sample")
    assert pid == "jo-smith"
    assert not (tmp_path / "profiles" / pid / "history.jsonl").exists()  # never copied
    blank = store.create_profile("New person")
    vb = Vocabulary(store, blank)
    assert vb.consent == {"store_history": False, "learn_from_history": False}
    ids = [p["id"] for p in store.list_profiles()]
    assert {"sample", "jo-smith", "new-person"} <= set(ids)


def test_atomic_write(tmp_path):
    p = tmp_path / "x" / "a.json"
    atomic_write_json(p, {"a": "é"})
    assert read_json(p) == {"a": "é"}
    assert json.loads(p.read_text(encoding="utf-8")) == {"a": "é"}
    assert [f.name for f in p.parent.iterdir()] == ["a.json"]  # no temp files left
