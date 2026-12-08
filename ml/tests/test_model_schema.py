from intellicomm_ml.predictor import BOS


def test_top_level_schema(model, word_ids):
    assert model["format"] == "intellicomm-ngram-v1"
    assert model["synthetic_training_data"] is True
    assert model["order"] == 3
    assert model["backoff"] == 0.4
    assert model["vocab"][0] == BOS
    assert set(model["vocab"][1:]) == word_ids
    assert isinstance(model["trained"], str) and len(model["trained"]) >= 10
    assert model["corpus"]["sentences"] > 1000 and model["corpus"]["tokens"] > model["corpus"]["sentences"]
    assert model["metadata"]["synthetic"] is True


def test_counts_consistent(model):
    vocab = set(model["vocab"])
    for w, c in model["unigram"].items():
        assert w in vocab and isinstance(c, int) and c > 0
    assert model["unigram"][BOS] == model["corpus"]["sentences"]
    for ctx, row in model["bigram"].items():
        assert ctx in vocab
        for w, c in row.items():
            assert w in vocab and w != BOS and isinstance(c, int) and c > 0
    assert BOS in model["bigram"]
    for ctx, row in model["trigram"].items():
        a, b = ctx.split(" ")
        assert a in vocab and b in vocab and b != BOS
        for w, c in row.items():
            assert w in vocab and w != BOS and c > 0
    assert sum(model["bigram"][BOS].values()) == model["corpus"]["sentences"]
    assert sum(c for w, c in model["unigram"].items() if w != BOS) == model["corpus"]["tokens"]
    # trigram keys always start a sentence with <s>
    assert any(k.startswith(BOS + " ") for k in model["trigram"])


def test_corpus_is_labelled_synthetic():
    import json
    from generate_dataset import DEFAULT_OUT
    if not DEFAULT_OUT.exists():
        import pytest
        pytest.skip("corpus not generated")
    with open(DEFAULT_OUT, encoding="utf-8") as f:
        lines = [json.loads(l) for l in f if l.strip()]
    assert lines[0]["_header"] is True and lines[0]["synthetic"] is True
    domains = set()
    for r in lines[1:]:
        assert r["synthetic"] is True
        assert r["split"] in ("train", "test")
        assert r["tokens"]
        domains.add(r["domain"])
    assert {"needs", "feelings", "social", "questions", "learning", "interests", "health",
            "emergency", "open"} <= domains
