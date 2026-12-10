import time

import pytest

from intellicomm_ml.predictor import BOS, NgramPredictor, Suggestion
from intellicomm_ml.vocab import load_phrases

SOURCES = {"trigram", "bigram", "unigram", "user", "phrase"}


def check(sugs, k):
    assert isinstance(sugs, list)
    assert len(sugs) <= k
    for s in sugs:
        assert isinstance(s, Suggestion)
        assert isinstance(s.id, str) and isinstance(s.score, float) and s.source in SOURCES
        assert 0.0 <= s.score <= 1.0
    if sugs:
        assert sum(s.score for s in sugs) == pytest.approx(1.0)
        scores = [s.score for s in sugs]
        assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize("k", [1, 3, 4, 10])
def test_types_k_and_normalisation(predictor, k):
    sugs = predictor.predict(["w.i", "w.want"], k=k)
    check(sugs, k)
    assert len(sugs) == k


def test_k_zero(predictor):
    assert predictor.predict(["w.i"], k=0) == []


def test_empty_context(predictor):
    sugs = predictor.predict([], k=4)
    check(sugs, 4)
    assert len(sugs) == 4
    assert sugs[0].id == "w.i"
    assert predictor.predict([BOS], k=4) == sugs


def test_bos_prefix_optional(predictor):
    assert predictor.predict(["w.i", "w.want"], k=5) == predictor.predict([BOS, "w.i", "w.want"], k=5)


def test_trigram_used(predictor):
    sugs = predictor.predict(["w.i", "w.want"], k=3)
    assert sugs[0].id == "w.to" and sugs[0].source == "trigram"


def test_never_bos_or_last(predictor, word_ids):
    for ctx in ([], ["w.i"], ["w.i", "w.want"], ["w.to"], ["w.very"], ["u.sam"]):
        sugs = predictor.predict(ctx, k=len(word_ids) + 5)
        ids = [s.id for s in sugs]
        assert BOS not in ids
        if ctx:
            assert ctx[-1] not in ids
        assert len(ids) == len(set(ids))


def test_candidate_filter(predictor):
    cands = {"w.water", "w.juice", "w.tea", "w.want"}
    sugs = predictor.predict(["w.i", "w.need"], k=10, candidates=cands)
    assert {s.id for s in sugs} <= cands
    assert len(sugs) == 4
    check(sugs, 10)
    # last token is removed even if it is a candidate
    sugs = predictor.predict(["w.i", "w.want"], k=10, candidates=cands)
    assert "w.want" not in {s.id for s in sugs}


def test_empty_candidates(predictor):
    assert predictor.predict(["w.i"], k=3, candidates=set()) == []
    assert predictor.predict(["w.i"], k=3, candidates={"w.i"}) == []


def test_unknown_words_still_returnable(predictor):
    sugs = predictor.predict(["w.i", "w.want"], k=5, candidates={"u.chess", "u.sam"})
    assert {s.id for s in sugs} == {"u.chess", "u.sam"}
    # tie between two unknown words broken by id
    assert [s.id for s in sugs] == ["u.chess", "u.sam"]
    check(sugs, 5)


def test_unknown_last_token(predictor):
    sugs = predictor.predict(["w.i", "w.want", "w.to", "w.play", "u.chess"], k=3)
    check(sugs, 3)
    assert len(sugs) == 3


def test_deterministic_tie_break(predictor):
    a = predictor.predict(["u.unknown"], k=50, candidates={"u.b", "u.a", "u.c"})
    assert [s.id for s in a] == ["u.a", "u.b", "u.c"]
    assert predictor.predict(["w.i"], k=20) == predictor.predict(["w.i"], k=20)


def test_user_model_effect(predictor, word_ids):
    cands = set(word_ids) | {"u.chess", "u.sam"}
    base = [s.id for s in predictor.predict(["w.i", "w.want", "w.to", "w.play"], k=3, candidates=cands)]
    assert "u.chess" not in base
    um = NgramPredictor.empty_user_model()
    for _ in range(20):
        um = NgramPredictor.update_user_model(um, ["w.i", "w.want", "w.to", "w.play", "u.chess", "w.with", "u.sam"])
    sugs = predictor.predict(["w.i", "w.want", "w.to", "w.play"], k=3, candidates=cands, user_model=um)
    check(sugs, 3)
    assert sugs[0].id == "u.chess" and sugs[0].source == "user"
    # with candidates=None the user-model words are candidates too
    sugs = predictor.predict(["w.play"], k=3, user_model=um)
    assert "u.chess" in [s.id for s in sugs]


def test_empty_user_model_no_effect(predictor):
    um = NgramPredictor.empty_user_model()
    assert predictor.predict(["w.i"], k=5, user_model=um) == predictor.predict(["w.i"], k=5)


def test_update_user_model_is_pure():
    um = NgramPredictor.empty_user_model()
    snapshot = repr(um)
    new = NgramPredictor.update_user_model(um, ["w.i", "w.want", "w.water"])
    assert repr(um) == snapshot
    assert new is not um
    assert new["unigram"] == {"w.i": 1, "w.want": 1, "w.water": 1}
    assert new["bigram"][BOS] == {"w.i": 1}
    assert new["bigram"]["w.i"] == {"w.want": 1}
    assert new["sentences"] == 1 and new["tokens"] == 3
    newer = NgramPredictor.update_user_model(new, [BOS, "w.i", "w.want"])
    assert new["unigram"]["w.i"] == 1 and newer["unigram"]["w.i"] == 2
    assert BOS not in newer["unigram"]
    # empty update returns an equal copy
    same = NgramPredictor.update_user_model(newer, [])
    assert same == newer and same is not newer


def test_suggest_phrases(predictor):
    phrases = load_phrases()
    sugs = predictor.suggest_phrases(["w.i", "w.need"], phrases, k=2)
    check(sugs, 2)
    assert len(sugs) == 2
    by_id = {p["id"]: p for p in phrases}
    for s in sugs:
        assert s.source == "phrase"
        toks = by_id[s.id]["tokens"]
        assert toks[:2] == ["w.i", "w.need"] and len(toks) > 2


def test_suggest_phrases_rules(predictor):
    phrases = [
        {"id": "p.a", "tokens": ["w.i", "w.need", "w.water"], "priority": 100},
        {"id": "p.b", "tokens": ["w.i", "w.need"], "priority": 100},           # nothing left
        {"id": "p.c", "tokens": ["w.i", "w.need", "w.help"], "priority": 100, "hidden": True},
        {"id": "p.d", "tokens": None, "priority": 100},
        {"id": "p.e", "tokens": ["w.you", "w.need", "w.water"], "priority": 100},
    ]
    assert [s.id for s in predictor.suggest_phrases(["w.i", "w.need"], phrases, k=5)] == ["p.a"]
    assert predictor.suggest_phrases([], phrases, k=5) == []
    assert predictor.suggest_phrases([BOS], phrases, k=5) == []
    assert predictor.suggest_phrases(["w.i", "w.need"], phrases, k=0) == []


def test_latency_under_5ms(predictor, word_ids):
    cands = set(word_ids) | {f"u.p{i}" for i in range(35)}   # ~400 candidates
    um = NgramPredictor.empty_user_model()
    um = NgramPredictor.update_user_model(um, ["w.i", "w.want", "u.p1"])
    ctxs = [[], ["w.i"], ["w.i", "w.want"], ["w.i", "w.want", "w.to"], ["u.p3"]]
    for c in ctxs:
        predictor.predict(c, k=4, candidates=cands)   # warm-up
    times = []
    for _ in range(40):
        for c in ctxs:
            t0 = time.perf_counter()
            predictor.predict(c, k=4, candidates=cands, user_model=um)
            times.append(time.perf_counter() - t0)
    times.sort()
    assert times[len(times) // 2] < 0.005, f"median {times[len(times) // 2] * 1000:.2f} ms"
