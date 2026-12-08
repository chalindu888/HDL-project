import json
from pathlib import Path

from evaluate import (FIRST_ITEM_DWELL_S, SCAN_PERIOD_S, BuilderLayout, scan_cost_sentence,
                      select_time)
from intellicomm_ml.vocab import load_words

PROFILE = Path(__file__).resolve().parents[2] / "shared" / "profiles" / "sample" / "profile.json"


def layout():
    with open(PROFILE, encoding="utf-8") as f:
        order = json.load(f)["word_group_order"]
    return BuilderLayout(load_words(), order)


def test_select_time():
    assert select_time(0) == FIRST_ITEM_DWELL_S == 2.25
    assert select_time(3) == 2.25 + 3 * SCAN_PERIOD_S


def test_no_prediction_cost_for_I():
    # "I": builder Words group 0 is at group index 1 (after Actions); pronouns item 0;
    # words page: group 1 (after Nav), item 0. Then Speak: Actions group 0, item 0.
    sel, secs, h, n = scan_cost_sentence(["w.i"], layout())
    assert sel == 6
    assert secs == select_time(1) + select_time(0) + select_time(1) + select_time(0) + 2 * select_time(0)
    assert h == n == 0


def test_prediction_hit_is_cheaper(predictor):
    lay = layout()
    cands = set(lay.word_group_of)
    sel_p, secs_p, hits, _ = scan_cost_sentence(["w.i", "w.want", "w.to"], lay, predictor, cands)
    sel_n, secs_n, _, _ = scan_cost_sentence(["w.i", "w.want", "w.to"], lay)
    assert hits == 3
    assert sel_p < sel_n and secs_p < secs_n
