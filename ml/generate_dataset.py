"""Generate the SYNTHETIC training/test corpus for IntelliComm word prediction.

No real user data is used. Sentences come from hand-written templates and
slot lists (below), expanded with a seeded random generator, plus the token
sequences of the 107 default phrases in shared/vocabulary/phrases.json.
Every sentence is checked with the vocabulary tokenizer; sentences that
cannot be fully tokenized are dropped (and counted).

Train/test split is BY TEMPLATE: within each domain about 20% of the
templates (at least one) are held out, chosen with the seeded RNG. All
sentences of a held-out template go to the test set, and any test sentence
whose text also occurs in the training set is removed, so test sentences are
never verbatim duplicates of training sentences. The default phrases are
always in the training set (they ship with the product).

Usage:  python ml/generate_dataset.py [--seed 20261208] [--out ml/data/synthetic_corpus.jsonl]
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

ML_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ML_DIR))

from intellicomm_ml.vocab import Vocabulary, load_phrases  # noqa: E402

DEFAULT_SEED = 20261208
DEFAULT_OUT = ML_DIR / "data" / "synthetic_corpus.jsonl"
SAMPLES_PER_TEMPLATE = 30
TEST_FRACTION = 0.2

# --------------------------------------------------------------------------
# Slot lists. "{NAME}" refers to another slot, "[a|b|]" picks one option
# ("" allowed). Only words that exist in the shared vocabulary are used; the
# tokenizer drops anything else.
# --------------------------------------------------------------------------
SLOTS: dict[str, list[str]] = {
    "FEEL": ["happy", "sad", "worried", "excited", "frustrated", "lonely", "scared", "angry",
             "tired", "calm", "bored", "proud", "confused", "nervous", "comfortable",
             "uncomfortable", "okay", "better"],
    "FEEL_POS": ["happy", "excited", "calm", "proud", "better", "okay", "comfortable"],
    "FEEL_NEG": ["sad", "worried", "frustrated", "lonely", "scared", "angry", "tired",
                 "bored", "confused", "nervous", "uncomfortable"],
    "INTENS": ["", "", "very", "really", "a little", "so"],
    "DRINK": ["water", "some water", "tea", "some tea", "coffee", "juice", "some juice"],
    "FOOD": ["food", "some food", "a snack", "breakfast", "lunch", "dinner"],
    "MEAL": ["breakfast", "lunch", "dinner"],
    "THING": ["my phone", "my tablet", "the computer", "my glasses", "a blanket", "my pillow",
              "my book", "my clothes", "the TV", "my medicine", "the light"],
    "PERSON": ["my mum", "my dad", "my family", "my friend", "my friends", "my teacher",
               "the doctor", "the nurse", "my carer", "my brother", "my sister", "mum", "dad"],
    "PERSON_BARE": ["mum", "dad", "my friend", "my teacher", "my brother", "my sister",
                    "the doctor", "the nurse", "my carer"],
    "PLACE": ["home", "school", "outside", "to the garden", "to the park", "to the shop",
              "to the kitchen", "to my bedroom", "to my room", "to class", "to the library",
              "to the beach", "to the hospital"],
    "PLACE_N": ["home", "school", "the garden", "the park", "the shop", "the kitchen",
                "my bedroom", "my room", "class", "the library", "the beach", "the hospital"],
    "BODY": ["head", "eyes", "ears", "mouth", "teeth", "throat", "neck", "shoulder", "arm",
             "hand", "back", "chest", "stomach", "leg", "knee", "foot", "skin"],
    "TIME": ["now", "today", "tomorrow", "later", "soon", "tonight", "this week", "next week",
             "in the morning", "this afternoon", "this evening", "after lunch", "before dinner"],
    "TIME_PAST": ["yesterday", "today", "this morning", "this week"],
    "INTEREST": ["music", "songs", "books", "a story", "sports", "football", "cricket",
                 "basketball", "swimming", "games", "video games", "technology", "computers",
                 "robots", "science", "art", "drawing", "painting", "cooking", "photography",
                 "nature", "animals", "the news", "hiking", "the outdoors"],
    "INTEREST_N": ["music", "songs", "books", "sports", "football", "cricket", "basketball",
                   "swimming", "games", "video games", "technology", "computers", "robots",
                   "science", "art", "drawing", "painting", "cooking", "photography", "nature",
                   "animals", "the news", "hiking"],
    "TOPIC": ["music", "science", "robots", "technology", "animals", "nature", "art", "sports",
              "football", "computers", "my day", "my idea", "my family", "my friends",
              "the news", "school", "the story", "the movie", "the game", "my holiday",
              "the trip"],
    "ACTIVITY": ["listen to music", "listen to some songs", "watch a movie", "watch TV",
                 "watch the TV show", "watch sports", "watch football", "watch cricket",
                 "watch the news", "play a game", "play video games", "play football",
                 "play basketball", "play cricket", "read a book", "read a story", "go outside",
                 "go to the park", "go to the garden", "go home", "go to the beach",
                 "go to the library", "go to the shop", "go swimming", "go hiking",
                 "talk to my friends", "talk to {PERSON_BARE}", "call my family", "call {PERSON_BARE}",
                 "visit my family", "visit my friends", "sing songs", "dance", "rest", "sleep",
                 "eat", "do some painting", "learn about science", "learn about robots",
                 "study", "take a break", "have a shower", "go for a walk", "walk outside",
                 "travel", "see my friends", "see my family", "use the computer", "use my tablet",
                 "look at the animals", "go on a trip", "share my idea", "write a story", "do some drawing"],
    "DESC": ["good", "bad", "big", "small", "hot", "cold", "new", "old", "fast", "slow", "easy",
             "hard", "important", "interesting", "boring", "funny", "beautiful", "nice",
             "wrong", "right", "different", "loud", "quiet"],
    "PAIN_LEVEL": ["mild", "moderate", "severe", "sharp", "dull", "getting worse", "worse",
                   "getting better", "better now", "not too bad"],
    "HELP_WITH": ["this", "that", "my phone", "my tablet", "the computer", "my clothes",
                  "the question", "my book", "my glasses", "the answer", "my work"],
}

# --------------------------------------------------------------------------
# Templates per domain: (template_id, pattern, weight). Weight scales the
# number of samples drawn (SAMPLES_PER_TEMPLATE * weight).
# --------------------------------------------------------------------------
TEMPLATES: dict[str, list[tuple[str, str, float]]] = {
    "needs": [
        ("needs.need_drink", "I [need|want] {DRINK} [|please|now]", 1.5),
        ("needs.can_i_have", "can I have {DRINK} please", 1.0),
        ("needs.can_i_have_food", "can I have {FOOD} [|please]", 1.0),
        ("needs.would_like", "I would like {DRINK}", 0.8),
        ("needs.give_me", "please give me {DRINK}", 0.6),
        ("needs.hungry", "I am [hungry|thirsty] [|can I have {FOOD}|I want {DRINK}]", 1.0),
        ("needs.bathroom", "I need [the bathroom|the toilet|to go to the bathroom|to go to the toilet] [|please|now]", 1.0),
        ("needs.position", "I want to [sit up|lie down|rest|sleep|sit in my chair|go to bed]", 1.0),
        ("needs.help_position", "please help me [sit up|lie down|get up|move]", 0.8),
        ("needs.temp", "I am too [hot|cold] [|please {OPENCLOSE} the window]", 1.0),
        ("needs.window", "please [open|close] the [window|door]", 0.8),
        ("needs.light", "please turn [on the light|on the TV|the light on|the TV on]", 0.6),
        ("needs.want_thing", "I want {THING}", 1.0),
        ("needs.bring", "can you [bring|give] me {THING} [|please]", 1.0),
        ("needs.need_thing", "I need [a blanket|my pillow|my glasses|my medicine|my phone|a break|more time]", 1.0),
        ("needs.change_pos", "please change my position", 0.4),
        ("needs.when_meal", "when is {MEAL}", 0.6),
    ],
    "feelings": [
        ("feelings.feel", "I feel {INTENS} {FEEL}", 1.5),
        ("feelings.am", "I am {INTENS} {FEEL}", 1.5),
        ("feelings.feel_time", "I feel {FEEL} {TIME}", 0.8),
        ("feelings.not_well", "I don't feel [well|good|okay] [|today|now]", 0.8),
        ("feelings.better", "I feel [better|much better|a little better] [|now|today]", 0.6),
        ("feelings.proud", "I am proud of [myself|you|my work]", 0.5),
        ("feelings.about", "I am {FEEL_NEG} about [my appointment|school|tomorrow|my work|my family]", 0.8),
        ("feelings.not_feel", "I am not [happy|okay|comfortable|tired|angry|sad]", 0.6),
        ("feelings.miss", "I feel lonely [|I miss {PERSON}]", 0.6),
        ("feelings.today_was", "today was a [good|bad|nice|hard|boring|funny] day", 0.6),
    ],
    "social": [
        ("social.hello", "hello [|how are you|{PERSON_BARE}]", 1.0),
        ("social.how_are_you", "how are you [|today]", 1.0),
        ("social.am_okay", "I am [okay|good|well|very well] thank you", 0.8),
        ("social.thanks", "thank you [|very much|for your help|for coming]", 1.0),
        ("social.miss", "I miss [you|{PERSON}]", 0.8),
        ("social.love", "I love [you|my family|{PERSON}]", 0.8),
        ("social.see_you", "see you [later|tomorrow|soon|next week]", 0.8),
        ("social.goodbye", "goodbye [|see you [later|tomorrow|soon]]", 0.6),
        ("social.agree", "I [agree|disagree] [|with you]", 0.6),
        ("social.that_is", "that is [very|really|] [funny|nice|good|interesting|right|wrong]", 0.8),
        ("social.tell_more", "tell me [more|about your day|about it|a story]", 0.8),
        ("social.how_day", "how was your [day|morning|evening]", 0.8),
        ("social.please_wait", "please wait [|a little|for me]", 0.5),
        ("social.yes_no", "[yes|no|maybe] [|please|thank you]", 0.8),
        ("social.nice_see", "it is nice to see you [|again]", 0.5),
    ],
    "questions": [
        ("questions.what_is", "what is [that|this|it]", 1.0),
        ("questions.where_going", "where are we going [|today|now|tomorrow]", 0.8),
        ("questions.when_is", "when is [lunch|dinner|breakfast|my appointment|the break|school]", 1.0),
        ("questions.who_coming", "who is coming [|today|tomorrow|to visit]", 0.8),
        ("questions.what_time", "what time is it", 0.6),
        ("questions.can_we", "can we [go outside|go home|go to the park|play a game|watch TV|read a book|go for a walk]", 1.2),
        ("questions.doing", "what are we doing [today|tomorrow|now|later|this afternoon]", 0.8),
        ("questions.where_is", "where is {PERSON_BARE_OR_THING}", 1.0),
        ("questions.when_going", "when are we going [home|outside|to the park|to school]", 0.8),
        ("questions.can_you", "can you [help me|show me|tell me|explain it again|come here|wait for me]", 1.2),
        ("questions.do_you", "do you want to {ACTIVITY}", 1.0),
        ("questions.are_you", "are you [okay|busy|ready|coming|happy|tired]", 0.8),
        ("questions.is_it", "is it [time for lunch|time for dinner|cold outside|hot outside|time to go|my turn]", 0.8),
        ("questions.will_you", "will you [come back|help me|call {PERSON_BARE}|wait for me|read a story] [|later|soon|tomorrow]", 0.8),
        ("questions.why", "why [|is that|are we going]", 0.5),
        ("questions.how_much", "how much [time|more] [|is it]", 0.4),
        ("questions.can_i", "can I [have more time|go outside|have a break|watch TV|go home|play]", 1.0),
    ],
    "learning": [
        ("learning.understand", "I [understand|don't understand] [|this|that|the question]", 1.0),
        ("learning.explain", "please explain [again|that again|it again|slowly|the question]", 0.8),
        ("learning.have", "I have [a question|an idea|the answer|a new idea]", 1.0),
        ("learning.know", "I [know|think I know] the answer", 0.6),
        ("learning.more_time", "I need more time [|please]", 0.6),
        ("learning.learn_about", "I want to learn [|about {TOPIC}]", 1.0),
        ("learning.show_me", "can you show me [|again|how|that again]", 0.6),
        ("learning.finished", "I [finished|have finished] [|my work|the book|the story]", 0.6),
        ("learning.this_is", "[this|that|it] is [very|really|too|] [hard|easy|boring|interesting|important|different]", 1.0),
        ("learning.ask", "I want to ask [something|a question|you something]", 0.6),
        ("learning.slow", "please [slow down|go slowly|say it again|wait]", 0.6),
        ("learning.read", "I want to read [a book|a story|the book|more]", 0.6),
        ("learning.wrong", "is that [right|wrong]", 0.4),
    ],
    "interests": [
        ("interests.like", "I [like|love|enjoy] {INTEREST}", 1.5),
        ("interests.want_activity", "I want to {ACTIVITY}", 2.0),
        ("interests.can_we_activity", "can we {ACTIVITY} [|today|later|now]", 1.0),
        ("interests.lets", "let's {ACTIVITY}", 1.0),
        ("interests.would_like", "I would like to [travel|go to the beach|go on holiday|go on a trip|{ACTIVITY}]", 0.8),
        ("interests.favourite", "my favourite [game|book|movie|story|food] is [good|funny|interesting|new|old]", 0.4),
        ("interests.dont_like", "I don't like {INTEREST}", 0.6),
        ("interests.watch", "I want to watch [the news|a movie|TV|football|cricket|basketball|sports|the TV show]", 0.8),
        ("interests.think_is", "I think {INTEREST_N} is [interesting|boring|good|important|different]", 0.6),
        ("interests.love_activity", "I love to {ACTIVITY}", 0.6),
    ],
    "health": [
        ("health.hurts", "my {BODY} hurts [|very much|a little|again|now]", 1.5),
        ("health.is_sore", "my {BODY} is [sore|itchy|numb|very sore]", 1.0),
        ("health.pain_in", "I have [|a] pain in my {BODY}", 1.0),
        ("health.pain_is", "the pain is {PAIN_LEVEL}", 1.0),
        ("health.feel", "I feel [dizzy|sick|hot|cold|very tired|numb|itchy]", 1.0),
        ("health.medicine", "I need my medicine [|now|please]", 0.8),
        ("health.call", "please call the [doctor|nurse] [|now|please]", 0.8),
        ("health.appointment", "when is my [appointment|medicine|doctor appointment]", 0.6),
        ("health.privacy", "I need privacy [|please]", 0.5),
        ("health.rest", "I want to rest [|now|for a little]", 0.6),
        ("health.itchy", "I am [itchy|in pain|sick|dizzy|hot|cold]", 0.8),
        ("health.temperature", "I have a temperature", 0.4),
        ("health.ache", "I have a [head|stomach|back] ache", 0.5),
        ("health.worse", "I feel [worse|better] [|today|now|again]", 0.6),
    ],
    "emergency": [
        ("emergency.help", "help [|me|me please|me now]", 1.0),
        ("emergency.need_help", "I need help [now|please|now please]", 1.0),
        ("emergency.call_family", "please call [my family|my mum|my dad|a doctor|a doctor now|the doctor now|the nurse now]", 1.0),
        ("emergency.cannot_breathe", "I [cannot|can't] breathe", 0.6),
        ("emergency.chest", "I have chest pain", 0.5),
        ("emergency.fallen", "I have fallen [|please help me|help]", 0.6),
        ("emergency.help_now", "please help me [|now]", 0.8),
        ("emergency.something_wrong", "something is wrong [|please help]", 0.5),
    ],
    "open": [
        ("open.want_because", "I want to {ACTIVITY} because I feel {FEEL_POS}", 1.2),
        ("open.feel_because", "I feel {FEEL} because I [miss {PERSON}|want to {ACTIVITY}|am tired|have a question]", 1.2),
        ("open.talk_about", "I want to talk about {TOPIC}", 1.2),
        ("open.help_with", "can you help me with {HELP_WITH} [|please]", 1.2),
        ("open.activity_time", "I want to {ACTIVITY} {TIME}", 1.2),
        ("open.person_coming", "[{PERSON}|my friends|my family] [is|are] coming {TIME}", 0.6),
        ("open.go_with", "I want to go {PLACE} with {PERSON}", 1.0),
        ("open.like_with", "I like to {ACTIVITY} with {PERSON}", 0.8),
        ("open.think", "I think [that|it] is {DESC}", 0.8),
        ("open.it_is", "it is [very|really|too|] {DESC} [|today]", 0.8),
        ("open.dont_want", "I don't want to {ACTIVITY} [|now|today]", 0.8),
        ("open.can_i_time", "can I {ACTIVITY} [now|later|today|tomorrow]", 0.8),
        ("open.together", "we can {ACTIVITY} together", 0.6),
        ("open.tell_you", "I want to tell you something [|about {TOPIC}]", 0.6),
        ("open.and", "I want to {ACTIVITY} and {ACTIVITY}", 0.6),
        ("open.but", "I want to {ACTIVITY} but I feel {FEEL_NEG}", 0.6),
        ("open.went", "I [was|am] at {PLACE_N} {TIME_PAST}", 0.5),
        ("open.need_to", "I need to [talk to {PERSON}|go {PLACE}|{ACTIVITY}]", 0.8),
        ("open.with_me", "do you want to {ACTIVITY} with me", 0.6),
        ("open.thank_help", "thank you for [help|your help|the {INTEREST_N}]", 0.4),
        ("open.if", "if it is [hot|cold|nice] [outside|today] can we {ACTIVITY}", 0.5),
        ("open.my_x_is", "my [friend|teacher|brother|sister|mum|dad] is [funny|nice|busy|here|coming|happy]", 0.6),
    ],
}

# Extra composite slot used by "questions.where_is".
SLOTS["PERSON_BARE_OR_THING"] = SLOTS["PERSON_BARE"] + SLOTS["THING"]
SLOTS["OPENCLOSE"] = ["open", "close"]

_ALT = re.compile(r"\[([^\[\]]*)\]")
_SLOT = re.compile(r"\{([A-Z_]+)\}")


def expand(pattern: str, rng: random.Random) -> str:
    """Expand [a|b] alternatives (innermost first) and {SLOT} references."""
    text = pattern
    for _ in range(50):
        changed = False
        m = _ALT.search(text)
        if m:
            text = text[:m.start()] + rng.choice(m.group(1).split("|")) + text[m.end():]
            changed = True
        else:
            m = _SLOT.search(text)
            if m:
                text = text[:m.start()] + rng.choice(SLOTS[m.group(1)]) + text[m.end():]
                changed = True
        if not changed:
            break
    return " ".join(text.split())


def choose_test_templates(rng: random.Random) -> set[str]:
    test = set()
    for domain in sorted(TEMPLATES):
        ids = sorted(t[0] for t in TEMPLATES[domain])
        n = max(1, round(len(ids) * TEST_FRACTION))
        test.update(rng.sample(ids, n))
    return test


def phrase_domain(category: str) -> str:
    return category.split(".", 1)[1] if category.startswith("cat.") else "phrases"


def generate(seed: int = DEFAULT_SEED, vocab: Vocabulary | None = None):
    """Return (records, stats). Fully determined by ``seed``."""
    vocab = vocab or Vocabulary.load()
    rng = random.Random(seed)
    test_templates = choose_test_templates(rng)
    records = []
    dropped = Counter()
    # 1. Default phrases (always train).
    for p in load_phrases():
        if not p.get("tokens"):
            dropped["phrases.untokenized"] += 1
            continue
        records.append({"tokens": list(p["tokens"]), "text": p["text"],
                        "domain": phrase_domain(p["category"]), "template": "phrase:" + p["id"],
                        "split": "train", "synthetic": True})
    # 2. Templates.
    for domain in sorted(TEMPLATES):
        for tid, pattern, weight in TEMPLATES[domain]:
            split = "test" if tid in test_templates else "train"
            n = max(1, round(SAMPLES_PER_TEMPLATE * weight))
            for _ in range(n):
                text = expand(pattern, rng)
                toks = vocab.tokenize(text)
                if not toks:
                    dropped[tid] += 1
                    continue
                records.append({"tokens": toks, "text": text, "domain": domain, "template": tid,
                                "split": split, "synthetic": True})
    # 3. Remove test sentences that duplicate a training sentence.
    train_keys = {tuple(r["tokens"]) for r in records if r["split"] == "train"}
    before = len(records)
    records = [r for r in records if r["split"] == "train" or tuple(r["tokens"]) not in train_keys]
    stats = {
        "seed": seed,
        "templates": sum(len(v) for v in TEMPLATES.values()),
        "test_templates": sorted(test_templates),
        "dropped_untokenizable": sum(dropped.values()),
        "dropped_by_template": dict(sorted(dropped.items())),
        "removed_test_duplicates_of_train": before - len(records),
        "sentences": len(records),
        "train_sentences": sum(r["split"] == "train" for r in records),
        "test_sentences": sum(r["split"] == "test" for r in records),
        "by_domain": dict(sorted(Counter(r["domain"] for r in records).items())),
    }
    return records, stats


def write_jsonl(records, path: Path, stats: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        header = {"_header": True, "synthetic": True, "generator": "ml/generate_dataset.py",
                  "note": "SYNTHETIC template-generated sentences. Not real user data.",
                  "stats": stats}
        f.write(json.dumps(header, ensure_ascii=False) + "\n")
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec.get("_header"):
                continue
            out.append(rec)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args(argv)
    records, stats = generate(args.seed)
    write_jsonl(records, args.out, stats)
    print(f"wrote {args.out} : {stats['sentences']} synthetic sentences "
          f"(train {stats['train_sentences']}, test {stats['test_sentences']}), "
          f"{stats['templates']} templates ({len(stats['test_templates'])} held out), "
          f"dropped {stats['dropped_untokenizable']} untokenizable, "
          f"removed {stats['removed_test_duplicates_of_train']} test duplicates")
    return stats


if __name__ == "__main__":
    main()
