import json

from intellicomm_ml.vocab import Vocabulary, load_phrases, normalise


def test_vocabulary_size(vocab):
    assert len(vocab) == 365


def test_simple_tokenize(vocab):
    assert vocab.tokenize("I want water") == ["w.i", "w.want", "w.water"]


def test_case_and_punctuation(vocab):
    assert vocab.tokenize("I NEED Water!!") == ["w.i", "w.need", "w.water"]
    assert vocab.tokenize("  i,  need... water? ") == ["w.i", "w.need", "w.water"]


def test_apostrophes(vocab):
    assert vocab.tokenize("I don't understand.") == ["w.i", "w.dont", "w.understand"]
    assert vocab.tokenize("Let’s play a game") == ["w.lets", "w.play", "w.a", "w.game"]


def test_greedy_longest_match(vocab):
    assert vocab.tokenize("can you help me") == ["w.can_you", "w.help", "w.me"]
    assert vocab.tokenize("what time is it") == ["w.what_time", "w.is_it"]
    assert vocab.tokenize("I want to lie down") == ["w.i", "w.want", "w.to", "w.lie_down"]
    assert vocab.tokenize("thank you") == ["w.thank_you"]
    # "can" alone when not followed by "you"
    assert vocab.tokenize("can we go") == ["w.can", "w.we", "w.go"]


def test_unknown_word_returns_none(vocab):
    assert vocab.tokenize("I want homework") is None
    assert vocab.tokenize("xyzzy") is None


def test_empty_text(vocab):
    assert vocab.tokenize("") == []
    assert vocab.tokenize("?!") == []


def test_extra_personal_words():
    v = Vocabulary.load(extra_words=[{"id": "u.ms_perera", "text": "Ms Perera"}])
    assert v.tokenize("call Ms Perera") == ["w.call", "u.ms_perera"]


def test_default_phrases_round_trip(vocab):
    """The tokenizer reproduces the stored tokens of the default phrases."""
    mismatches = []
    for p in load_phrases():
        if p.get("tokens"):
            got = vocab.tokenize(p["text"])
            if got != p["tokens"]:
                mismatches.append((p["id"], got, p["tokens"]))
    assert not mismatches, mismatches


def test_normalise():
    assert normalise("Don't  STOP, now!") == ["dont", "stop", "now"]
