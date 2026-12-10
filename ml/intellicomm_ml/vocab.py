"""Shared vocabulary loading and a text <-> word-id tokenizer.

Standard library only. The tokenizer does a greedy longest match of up to
three words (``MAX_WORDS``), case-insensitive, with punctuation stripped.
Apostrophes are removed inside words (so "don't" == "dont"), every other
punctuation character becomes a space.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
VOCAB_DIR = REPO_ROOT / "shared" / "vocabulary"
MAX_WORDS = 3

_APOSTROPHES = re.compile(r"['’‘`]")
_NON_WORD = re.compile(r"[^0-9a-z]+")


def normalise(text: str) -> list[str]:
    """Lower-case, drop apostrophes, turn other punctuation into spaces, split."""
    text = _APOSTROPHES.sub("", text.lower())
    return [w for w in _NON_WORD.split(text) if w]


def _load_items(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)["items"]


def load_words(vocab_dir: Path | str = VOCAB_DIR) -> list[dict]:
    """Built-in words (core + extended), in file order."""
    vocab_dir = Path(vocab_dir)
    return _load_items(vocab_dir / "core.json") + _load_items(vocab_dir / "extended.json")


def load_phrases(vocab_dir: Path | str = VOCAB_DIR) -> list[dict]:
    return _load_items(Path(vocab_dir) / "phrases.json")


def load_word_groups(vocab_dir: Path | str = VOCAB_DIR) -> list[dict]:
    with open(Path(vocab_dir) / "categories.json", encoding="utf-8") as f:
        return json.load(f)["word_groups"]


class Vocabulary:
    """Word list with id lookup and a greedy longest-match tokenizer."""

    def __init__(self, words: list[dict]):
        self.words = list(words)
        self.by_id: dict[str, dict] = {}
        self._lookup: dict[tuple[str, ...], str] = {}
        for w in self.words:
            self.by_id[w["id"]] = w
            key = tuple(normalise(w["text"]))
            if key and len(key) <= MAX_WORDS:
                # First definition wins (stable); duplicates are not expected.
                self._lookup.setdefault(key, w["id"])

    @classmethod
    def load(cls, vocab_dir: Path | str = VOCAB_DIR, extra_words: list[dict] | None = None) -> "Vocabulary":
        return cls(load_words(vocab_dir) + list(extra_words or []))

    def __contains__(self, word_id: str) -> bool:
        return word_id in self.by_id

    def __len__(self) -> int:
        return len(self.words)

    def ids(self) -> list[str]:
        return [w["id"] for w in self.words]

    def text(self, word_id: str) -> str:
        return self.by_id[word_id]["text"]

    def detokenize(self, ids: list[str]) -> str:
        return " ".join(self.text(i) for i in ids)

    def tokenize(self, text: str) -> list[str] | None:
        """Return word ids, or ``None`` if any word cannot be matched."""
        words = normalise(text)
        out: list[str] = []
        i = 0
        while i < len(words):
            for n in range(min(MAX_WORDS, len(words) - i), 0, -1):
                wid = self._lookup.get(tuple(words[i:i + n]))
                if wid is not None:
                    out.append(wid)
                    i += n
                    break
            else:
                return None
        return out
