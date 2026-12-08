"""Display-text grammar assistance (contracts-events.md §6).

Allowed changes ONLY - the words and their meaning never change:

* capitalise the first letter
* final "?" if the first token is a question word or an auxiliary
  (``grammar.aux``), otherwise "."  (an existing final . ? ! is kept)
* "a" -> "an" before a vowel sound
* fix spacing
"""

from __future__ import annotations

import re

# Words starting with a vowel letter but a consonant sound, and the reverse.
_CONSONANT_SOUND = re.compile(r"^(uni|use|usu|uti|ure|eu|ewe|one|once|ubiq|uk\b|us\b)", re.I)
_VOWEL_SOUND_H = re.compile(r"^(hour|honest|honou?r|heir)", re.I)


def starts_with_vowel_sound(word: str) -> bool:
    w = word.strip()
    if not w:
        return False
    if _VOWEL_SOUND_H.match(w):
        return True
    if _CONSONANT_SOUND.match(w):
        return False
    return w[0].lower() in "aeiou"


def is_question_start(token: dict) -> bool:
    return token.get("type") == "question" or bool((token.get("grammar") or {}).get("aux"))


def raw_text(tokens: list[dict]) -> str:
    return " ".join(t.get("text", "") for t in tokens)


def display_text(tokens: list[dict], field: str = "text") -> str:
    """tokens: word dicts with text/speech, type, grammar."""
    words = [" ".join(str(t.get(field) or t.get("text") or "").split()) for t in tokens]
    words = [w for w in words if w]
    if not words:
        return ""
    for i in range(len(words) - 1):
        if words[i].lower() == "a" and starts_with_vowel_sound(words[i + 1]):
            words[i] = "An" if words[i] == "A" else "an"
    text = " ".join(words)
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)  # no space before punctuation
    text = text[0].upper() + text[1:]
    if text[-1] not in ".?!":
        text += "?" if is_question_start(tokens[0]) else "."
    return text
