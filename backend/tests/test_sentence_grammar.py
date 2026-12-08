import re

from intellicomm_backend import grammar
from intellicomm_backend.sentence import Sentence


def test_undo_every_operation():
    s = Sentence()
    assert not s.can_undo
    s.add("w.i")
    s.add("w.want")
    s.add_many(["w.to", "w.go"])
    assert s.tokens == ["w.i", "w.want", "w.to", "w.go"]
    s.delete_last()
    s.clear()
    assert s.tokens == []
    assert s.undo() and s.tokens == ["w.i", "w.want", "w.to"]  # undo clear
    assert s.undo() and s.tokens == ["w.i", "w.want", "w.to", "w.go"]  # undo delete
    assert s.undo() and s.tokens == ["w.i", "w.want"]  # add_many is one step
    assert s.undo() and s.undo() and s.tokens == []
    assert not s.undo()


def test_noop_operations_are_not_undo_steps():
    s = Sentence()
    assert not s.delete_last() and not s.clear() and not s.add_many([])
    assert not s.can_undo


def W(text, type_="noun", **gram):
    return {"text": text, "speech": text, "type": type_, "grammar": gram}


def test_capitalise_and_period():
    toks = [W("i", "pronoun"), W("want"), W("water")]
    assert grammar.display_text(toks) == "I want water."
    assert grammar.raw_text(toks) == "i want water"


def test_question_mark_for_question_or_aux():
    assert grammar.display_text([W("where", "question"), W("is"), W("it")]) == "Where is it?"
    assert grammar.display_text([W("can", "verb", aux=True), W("we"), W("go")]) == "Can we go?"
    assert grammar.display_text([W("can you", "question"), W("help")]) == "Can you help?"


def test_a_an():
    assert grammar.display_text([W("I"), W("want"), W("a"), W("apple")]) == "I want an apple."
    assert grammar.display_text([W("a"), W("idea")]) == "An idea."
    assert grammar.display_text([W("a"), W("university")]) == "A university."
    assert grammar.display_text([W("a"), W("hour")]) == "An hour."
    assert grammar.display_text([W("a"), W("book")]) == "A book."


def test_spacing_and_empty():
    assert grammar.display_text([W("  I "), W("want   to"), W("go")]) == "I want to go."
    assert grammar.display_text([]) == ""


def test_grammar_never_changes_words():
    import itertools

    vocab = [W("I", "pronoun"), W("a"), W("idea"), W("is", "verb", aux=True),
             W("what", "question"), W("not", "negation"), W("orange")]
    for combo in itertools.product(vocab, repeat=3):
        toks = list(combo)
        out = grammar.display_text(toks)
        got = re.findall(r"[a-z']+", out.lower())
        want = [w for t in toks for w in t["text"].lower().split()]
        assert len(got) == len(want)
        for g, w in zip(got, want):
            assert g == w or (w == "a" and g == "an")
