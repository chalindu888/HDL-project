import json

from export_fpga import build_table, mem_lines, top_words
from generate_dataset import generate
from train import train


def _model(seed):
    records, stats = generate(seed)
    train_toks = [r["tokens"] for r in records if r["split"] == "train"]
    return records, stats, train(train_toks, ["w.i"], seed=seed, trained="2000-01-01")


def test_same_seed_same_outputs():
    r1, s1, m1 = _model(123)
    r2, s2, m2 = _model(123)
    assert r1 == r2 and s1 == s2
    assert json.dumps(m1, sort_keys=True) == json.dumps(m2, sort_keys=True)
    i1 = top_words(m1)
    assert mem_lines(build_table(m1, i1), i1) == mem_lines(build_table(m2, top_words(m2)), top_words(m2))


def test_different_seed_differs():
    r1, _, _ = _model(1)
    r2, _, _ = _model(2)
    assert [r["text"] for r in r1] != [r["text"] for r in r2]


def test_split_by_template_and_no_duplicates():
    records, stats, _ = _model(7)
    train_t = {r["template"] for r in records if r["split"] == "train"}
    test_t = {r["template"] for r in records if r["split"] == "test"}
    assert not (train_t & test_t)
    train_keys = {tuple(r["tokens"]) for r in records if r["split"] == "train"}
    assert all(tuple(r["tokens"]) not in train_keys for r in records if r["split"] == "test")
    assert stats["dropped_untokenizable"] == 0
    assert all(r["synthetic"] is True for r in records)
    # default phrases are all in train
    assert sum(r["template"].startswith("phrase:") for r in records) == 107


def test_committed_model_matches_regeneration(model):
    """The shipped model equals a fresh training run with its recorded seed."""
    from intellicomm_ml.vocab import load_words
    seed = model["metadata"]["seed"]
    records, _ = generate(seed)
    fresh = train([r["tokens"] for r in records if r["split"] == "train"],
                  [w["id"] for w in load_words()], seed=seed, trained=model["trained"],
                  source_counts=model["metadata"].get("source"))
    assert fresh == model
