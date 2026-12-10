from intellicomm_backend.pages import (MAX_GROUPS, MAX_ITEMS, PageComposer, PageSpec,
                                       builder_spec, home_spec)
from intellicomm_backend.vocabulary import Vocabulary


def composer(store, sugg=None):
    v = Vocabulary(store, "sample")
    s = sugg or (lambda wg, k: [])
    return v, PageComposer(v, s, lambda: [])


def check_page(page):
    items, groups = page["items"], page["groups"]
    assert 1 <= len(items) <= MAX_ITEMS
    assert len(groups) <= MAX_GROUPS
    assert [it["index"] for it in items] == list(range(len(items)))
    for g in groups:
        assert g["length"] >= 1 and g["start"] + g["length"] <= len(items)
    # groups are contiguous and cover every item exactly once
    pos = 0
    for g in groups:
        assert g["start"] == pos
        pos += g["length"]
    assert pos == len(items)


def all_specs(v):
    specs = [home_spec(), builder_spec(), PageSpec("saved", home_spec()),
             PageSpec("history", home_spec()), PageSpec("emergency", home_spec()),
             PageSpec("confirm", home_spec(), {"text": "Hi.", "tokens": ["w.hello"]})]
    specs += [PageSpec(f"phrases:{c['id']}", home_spec()) for c in v.ordered_categories()]
    specs += [PageSpec(f"words:{g['id']}", builder_spec()) for g in v.ordered_word_groups()]
    return specs


def test_every_standard_page_respects_limits(store):
    v, c = composer(store)
    for spec in all_specs(v):
        page = c.compose(spec)
        check_page(page)
        if spec.kind not in ("emergency", "confirm", "words"):
            assert all(g["length"] <= 6 for g in page["groups"]), spec.page_id


def test_big_word_group_fits_in_16_groups(store):
    v, c = composer(store, lambda wg, k: [{"id": "w.go", "score": 1.0}])
    page = c.compose(PageSpec("words:wg.verbs", builder_spec()))
    check_page(page)
    assert len(page["groups"]) <= 16
    n_verbs = len(v.words_in_group("wg.verbs"))
    assert n_verbs > 90
    assert sum(1 for it in page["items"] if it["kind"] == "word") == n_verbs


def test_home_layout(store):
    v, c = composer(store)
    page = c.compose(home_spec())
    labels = [g["label"] for g in page["groups"]]
    assert labels[:3] == ["Quick", "Talk", "More"]
    quick = [it["ref_id"] for it in page["items"][:4]]
    assert quick == ["act.emergency", "act.builder", "act.saved", "act.history"]
    talk = [it["ref_id"] for it in page["items"][4:8]]
    assert talk == v.profile["category_order"][:4]


def test_category_order_and_hidden(store):
    v, c = composer(store)
    order = list(reversed(v.profile["category_order"]))
    v.category_reorder("phrases", order)
    v.category_set_hidden(order[0], True)
    page = c.compose(home_spec())
    cats = [it["ref_id"] for it in page["items"] if it["kind"] == "category"]
    assert cats == order[1:]


def test_builder_layout_and_word_group_order(store):
    v, c = composer(store, lambda wg, k: [{"id": "w.i", "score": 0.5}])
    v.category_reorder("words", ["wg.time", "wg.pronouns"])
    page = c.compose(builder_spec())
    labels = [g["label"] for g in page["groups"]]
    assert labels[0] == "Suggestions" and labels[1] == "Actions"
    actions = [it["ref_id"] for it in page["items"] if it["kind"] == "action"]
    assert actions == ["act.speak", "act.undo", "act.delete_word", "act.clear",
                       "act.save_phrase", "act.home"]
    wgs = [it["ref_id"] for it in page["items"] if it["kind"] == "word_group"]
    assert wgs[:2] == ["wg.time", "wg.pronouns"]


def test_builder_without_suggestions_leaves_group_out(store):
    v, c = composer(store)
    page = c.compose(builder_spec())
    assert page["groups"][0]["label"] == "Actions"


def test_hidden_word_not_on_page_and_personal_first(store):
    v, c = composer(store)
    v.set_hidden("w.mom", True) if v.get("w.mom") else None
    page = c.compose(PageSpec("words:wg.people", builder_spec()))
    words = [it["ref_id"] for it in page["items"] if it["kind"] == "word"]
    assert words[:3] == ["u.sam", "u.grandma", "u.ms_perera"]
    if v.get("w.mom"):
        assert "w.mom" not in words
    v.set_hidden("u.sam", True)
    page = c.compose(PageSpec("words:wg.people", builder_spec()))
    assert "u.sam" not in [it["ref_id"] for it in page["items"]]


def test_emergency_page_is_flat(store):
    v, c = composer(store)
    page = c.compose(PageSpec("emergency", home_spec()))
    assert len(page["groups"]) == 1
    refs = [it["ref_id"] for it in page["items"]]
    assert refs[0] == "p.i_need_help_now"
    assert refs[-2:] == ["act.emergency_clear", "act.back"]


def test_confirm_page(store):
    v, c = composer(store)
    page = c.compose(PageSpec("confirm", home_spec(), {"text": "Hi.", "tokens": ["w.hello"]}))
    assert [it["ref_id"] for it in page["items"]] == \
        ["act.confirm_speak", "act.add_to_sentence", "act.cancel"]
    assert page["title"] == "Hi."
    page = c.compose(PageSpec("confirm", home_spec(), {"text": "Hi.", "tokens": None}))
    assert [it["ref_id"] for it in page["items"]] == ["act.confirm_speak", "act.cancel"]


def test_phrases_sorted_by_priority(store):
    v, c = composer(store)
    page = c.compose(PageSpec("phrases:cat.needs", home_spec()))
    prios = [v.get(it["ref_id"])["priority"] for it in page["items"] if it["kind"] == "phrase"]
    assert prios == sorted(prios, reverse=True)
    assert page["items"][0]["ref_id"] == "act.back"
    assert page["breadcrumb"] == ["Home", "Needs"]
