"""Vocabulary and profile data (docs/vocabulary-model.md).

Built-in data (shared/vocabulary) is read-only. Everything the caregiver
changes is stored in the profile folder (see storage.py):

* hidden built-in items and categories -> ``profile.hidden_items``
* edits to built-in items               -> ``profile.item_overrides`` {id: changes}
  (an additive runtime field; IDs never change)
* personal words                        -> ``personal.json``
* saved / caregiver phrases             -> ``saved_phrases.json``
* user categories                       -> ``profile.custom_categories``
"""

from __future__ import annotations

import copy
import datetime as _dt
import logging
import re
from pathlib import Path
from typing import Any, Optional

from . import storage as S
from .paths import VOCAB_DIR

log = logging.getLogger(__name__)

WORD_TYPES = {"pronoun", "verb", "noun", "adjective", "adverb", "connector", "negation",
              "question", "time", "interjection", "name"}
HISTORY_MAX_EVENT = 50


class VocabError(ValueError):
    """A caregiver command could not be applied (message is user-facing)."""


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def load_builtin(vocab_dir: Path = VOCAB_DIR) -> dict:
    cats = S.read_json(vocab_dir / "categories.json", {})
    core = S.read_json(vocab_dir / "core.json", {}).get("items", [])
    ext = S.read_json(vocab_dir / "extended.json", {}).get("items", [])
    phrases = S.read_json(vocab_dir / "phrases.json", {}).get("items", [])
    if not core or not phrases:
        raise RuntimeError(f"built-in vocabulary missing or empty in {vocab_dir}")
    return {
        "phrase_categories": cats.get("phrase_categories", []),
        "word_groups": cats.get("word_groups", []),
        "words": core + ext,
        "phrases": phrases,
    }


_BUILTIN_CACHE: dict[str, dict] = {}


def builtin(vocab_dir: Path = VOCAB_DIR) -> dict:
    key = str(vocab_dir)
    if key not in _BUILTIN_CACHE:
        _BUILTIN_CACHE[key] = load_builtin(vocab_dir)
    return _BUILTIN_CACHE[key]


class Vocabulary:
    def __init__(self, store: S.ProfileStore, profile_id: str,
                 vocab_dir: Path = VOCAB_DIR) -> None:
        self.store = store
        self.profile_id = profile_id
        self.dir = store.profile_dir(profile_id)
        b = builtin(vocab_dir)
        self._b_cats = copy.deepcopy(b["phrase_categories"])
        self._b_wgs = copy.deepcopy(b["word_groups"])
        self._b_words = copy.deepcopy(b["words"])
        self._b_phrases = copy.deepcopy(b["phrases"])
        self.reload()

    # ------------------------------------------------------------ loading
    def reload(self) -> None:
        p = S.read_json(self.dir / "profile.json", {}) or {}
        defaults = S.blank_profile(self.profile_id, self.profile_id)
        for key, val in defaults.items():
            p.setdefault(key, val)
        # Fill in missing settings keys from the defaults (never overwrite).
        for sec, vals in S.DEFAULT_SETTINGS.items():
            p["settings"].setdefault(sec, {})
            for k, v in vals.items():
                p["settings"][sec].setdefault(k, v)
        p.setdefault("item_overrides", {})
        self.profile = p
        self.personal = (S.read_json(self.dir / "personal.json", {}) or {}).get("items", [])
        self.saved = (S.read_json(self.dir / "saved_phrases.json", {}) or {}).get("items", [])
        self.history = S.read_jsonl(self.dir / "history.jsonl")
        self.user_model = S.read_json(self.dir / "user_model.json", None)
        self._index()

    def _index(self) -> None:
        self._builtin_ids = {x["id"] for x in self._b_cats + self._b_wgs + self._b_words
                             + self._b_phrases}
        self.by_id: dict[str, dict] = {}
        for x in self.all_categories() + self.all_word_groups() + self.words() + self.phrases() \
                + self.saved_phrases():
            self.by_id[x["id"]] = x

    # ------------------------------------------------------------- saving
    def save_profile(self) -> None:
        S.atomic_write_json(self.dir / "profile.json", self.profile)

    def save_personal(self) -> None:
        S.atomic_write_json(self.dir / "personal.json",
                            {"version": 1, "dataset": "personal", "items": self.personal})

    def save_saved(self) -> None:
        S.atomic_write_json(self.dir / "saved_phrases.json",
                            {"version": 1, "dataset": "saved_phrases", "items": self.saved})

    # ------------------------------------------------------------ helpers
    @property
    def settings(self) -> dict:
        return self.profile["settings"]

    @property
    def consent(self) -> dict:
        return self.profile["consent"]

    @property
    def display_name(self) -> str:
        return self.profile.get("display_name", self.profile_id)

    def _effective(self, item: dict) -> dict:
        x = copy.deepcopy(item)
        if not x.get("user_defined"):
            x.update(self.profile["item_overrides"].get(x["id"], {}))
            x["hidden"] = x["id"] in self.profile["hidden_items"]
        else:
            x["hidden"] = bool(x.get("hidden", False))
        return x

    def is_builtin(self, item_id: str) -> bool:
        return item_id in self._builtin_ids

    def get(self, item_id: str) -> Optional[dict]:
        return self.by_id.get(item_id)

    def is_hidden(self, item_id: str) -> bool:
        x = self.by_id.get(item_id)
        return bool(x and x.get("hidden"))

    # ----------------------------------------------------------- datasets
    def words(self) -> list[dict]:
        """Core + extended + personal words, with overrides and hidden flags."""
        return [self._effective(w) for w in self._b_words + self.personal]

    def phrases(self) -> list[dict]:
        return [self._effective(p) for p in self._b_phrases]

    def saved_phrases(self) -> list[dict]:
        return [self._effective(p) for p in self.saved]

    def _custom(self, kind: str) -> list[dict]:
        return [self._effective(c) for c in self.profile["custom_categories"]
                if c.get("kind") == kind]

    def all_categories(self) -> list[dict]:
        return [self._effective(c) for c in self._b_cats] + self._custom("phrases")

    def all_word_groups(self) -> list[dict]:
        return [self._effective(c) for c in self._b_wgs] + self._custom("words")

    def _ordered(self, items: list[dict], order: list[str]) -> list[dict]:
        pos = {cid: i for i, cid in enumerate(order)}
        return sorted(items, key=lambda c: (pos.get(c["id"], len(pos)), c.get("order", 0)))

    def ordered_categories(self, include_hidden: bool = False) -> list[dict]:
        cats = self._ordered(self.all_categories(), self.profile.get("category_order", []))
        return cats if include_hidden else [c for c in cats if not c["hidden"]]

    def ordered_word_groups(self, include_hidden: bool = False) -> list[dict]:
        wgs = self._ordered(self.all_word_groups(), self.profile.get("word_group_order", []))
        return wgs if include_hidden else [c for c in wgs if not c["hidden"]]

    def visible_words(self) -> list[dict]:
        return [w for w in self.words() if not w["hidden"]]

    def words_in_group(self, wg_id: str) -> list[dict]:
        """Visible words of a word group: personal words first, then priority."""
        ws = [w for w in self.visible_words() if w.get("category") == wg_id]
        return sorted(ws, key=lambda w: (not w.get("user_defined"), -int(w.get("priority", 0))))

    def phrases_in_category(self, cat_id: str) -> list[dict]:
        items = [p for p in self.phrases() + self.saved_phrases()
                 if p.get("category") == cat_id and not p["hidden"]]
        return sorted(items, key=lambda p: -int(p.get("priority", 0)))

    def visible_saved(self) -> list[dict]:
        return [p for p in self.saved_phrases() if not p["hidden"]]

    def phrase_by_legacy_id(self, legacy_id: int) -> Optional[dict]:
        for p in self.phrases():
            if p.get("legacy_id") == legacy_id:
                return p
        return None

    def color_of(self, cat_id: Optional[str]) -> str:
        c = self.by_id.get(cat_id or "")
        return (c or {}).get("color", "#475569")

    # ------------------------------------------------------- tokenizing
    def tokenize(self, text: str) -> Optional[list[str]]:
        """Greedy longest match of ``text`` against visible word texts.

        Returns the word IDs, or None if some part cannot be matched.
        """
        words = re.findall(r"[a-z0-9']+", text.lower())
        if not words:
            return None
        table: dict[tuple[str, ...], tuple[tuple, str]] = {}
        for w in self.words():
            key = tuple(re.findall(r"[a-z0-9']+", w["text"].lower()))
            if not key:
                continue
            # Prefer visible, then personal, then higher priority.
            rank = (not w["hidden"], bool(w.get("user_defined")), int(w.get("priority", 0)))
            if key not in table or rank > table[key][0]:
                table[key] = (rank, w["id"])
        longest = max(len(k) for k in table)
        out, i = [], 0
        while i < len(words):
            for n in range(min(longest, len(words) - i), 0, -1):
                hit = table.get(tuple(words[i:i + n]))
                if hit:
                    out.append(hit[1])
                    i += n
                    break
            else:
                return None
        return out

    # ------------------------------------------------- caregiver commands
    def _require(self, item_id: Any) -> dict:
        if not isinstance(item_id, str) or item_id not in self.by_id:
            raise VocabError(f"unknown id: {item_id!r}")
        return self.by_id[item_id]

    def _check_word_group(self, wg: Any) -> None:
        if not any(g["id"] == wg for g in self.all_word_groups()):
            raise VocabError(f"unknown word group: {wg!r}")

    @staticmethod
    def _text(value: Any, field: str, max_len: int = 80) -> str:
        if not isinstance(value, str) or not value.strip():
            raise VocabError(f"{field} must be a non-empty string")
        value = " ".join(value.split())
        if len(value) > max_len:
            raise VocabError(f"{field} is too long (max {max_len})")
        return value

    def vocab_add(self, item: Any) -> str:
        if not isinstance(item, dict):
            raise VocabError("item must be an object")
        text = self._text(item.get("text"), "text")
        speech = self._text(item.get("speech") or text, "speech")
        wtype = item.get("type")
        if wtype not in WORD_TYPES:
            raise VocabError(f"type must be one of {sorted(WORD_TYPES)}")
        category = item.get("category")
        self._check_word_group(category)
        icon = item.get("icon") or ""
        if not isinstance(icon, str):
            raise VocabError("icon must be a string")
        new_id = S.unique_id("u.", text, self.by_id.keys())
        self.personal.append({
            "id": new_id, "text": text, "speech": speech, "category": category,
            "type": wtype, "icon": icon, "priority": 80, "grammar": {},
            "user_defined": True, "hidden": False,
        })
        self.save_personal()
        self._index()
        return new_id

    def vocab_update(self, item_id: Any, changes: Any) -> None:
        item = self._require(item_id)
        if not isinstance(changes, dict) or not changes:
            raise VocabError("changes must be a non-empty object")
        allowed = {"text", "speech", "icon", "category", "type", "priority"}
        bad = set(changes) - allowed
        if bad:
            raise VocabError(f"cannot change: {sorted(bad)} (ids never change)")
        is_word = any(w["id"] == item_id for w in self.words())
        is_phrase = not is_word and any(p["id"] == item_id
                                        for p in self.phrases() + self.saved_phrases())
        if not (is_word or is_phrase):
            raise VocabError("vocab_update works on words and phrases")
        clean: dict[str, Any] = {}
        for k, v in changes.items():
            if k in ("text", "speech"):
                clean[k] = self._text(v, k, 200 if is_phrase else 80)
            elif k == "icon":
                if not isinstance(v, str):
                    raise VocabError("icon must be a string")
                clean[k] = v
            elif k == "priority":
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100:
                    raise VocabError("priority must be a number 0-100")
                clean[k] = int(v)
            elif k == "type":
                if not is_word or v not in WORD_TYPES:
                    raise VocabError(f"type must be one of {sorted(WORD_TYPES)} (words only)")
                clean[k] = v
            elif k == "category":
                if is_word:
                    self._check_word_group(v)
                elif not (v == "cat.saved" or any(c["id"] == v for c in self.all_categories())):
                    raise VocabError(f"unknown category: {v!r}")
                clean[k] = v
        if item.get("user_defined"):
            target = next(x for x in self.personal + self.saved if x["id"] == item_id)
            target.update(clean)
            self.save_personal() if is_word else self.save_saved()
        else:
            self.profile["item_overrides"].setdefault(item_id, {}).update(clean)
            self.save_profile()
        self._index()

    def set_hidden(self, item_id: Any, hidden: Any) -> None:
        item = self._require(item_id)
        if not isinstance(hidden, bool):
            raise VocabError("hidden must be true or false")
        if item.get("user_defined"):
            for coll, save in ((self.personal, self.save_personal),
                               (self.saved, self.save_saved),
                               (self.profile["custom_categories"], self.save_profile)):
                for x in coll:
                    if x["id"] == item_id:
                        x["hidden"] = hidden
                        save()
        else:
            hid = self.profile["hidden_items"]
            if hidden and item_id not in hid:
                hid.append(item_id)
            elif not hidden and item_id in hid:
                hid.remove(item_id)
            self.save_profile()
        self._index()

    def vocab_delete(self, item_id: Any) -> None:
        self._require(item_id)
        if not (isinstance(item_id, str) and item_id.startswith("u.")):
            raise VocabError("only user-defined words (u.*) can be deleted; hide built-in items")
        self.personal = [w for w in self.personal if w["id"] != item_id]
        self.save_personal()
        self._index()

    def category_add(self, label: Any, kind: Any, icon: Any = None, color: Any = None) -> str:
        label = self._text(label, "label", 40)
        if kind not in ("phrases", "words"):
            raise VocabError('kind must be "phrases" or "words"')
        if icon is not None and not isinstance(icon, str):
            raise VocabError("icon must be a string")
        if color is not None and not (isinstance(color, str)
                                      and re.fullmatch(r"#[0-9A-Fa-f]{6}", color)):
            raise VocabError("color must look like #RRGGBB")
        new_id = S.unique_id("ucat.", label, self.by_id.keys())
        siblings = self.all_categories() if kind == "phrases" else self.all_word_groups()
        cat = {"id": new_id, "label": label, "icon": icon or "",
               "color": color or "#475569", "order": len(siblings), "kind": kind,
               "user_defined": True, "hidden": False}
        if kind == "words":
            cat["default_type"] = "noun"
        self.profile["custom_categories"].append(cat)
        order_key = "category_order" if kind == "phrases" else "word_group_order"
        self.profile.setdefault(order_key, [])
        if not self.profile[order_key]:
            self.profile[order_key] = [c["id"] for c in siblings]
        self.profile[order_key].append(new_id)
        self.save_profile()
        self._index()
        return new_id

    def category_reorder(self, kind: Any, order: Any) -> None:
        if kind not in ("phrases", "words"):
            raise VocabError('kind must be "phrases" or "words"')
        if not isinstance(order, list) or not all(isinstance(x, str) for x in order):
            raise VocabError("order must be a list of ids")
        if len(set(order)) != len(order):
            raise VocabError("order has duplicate ids")
        current = self.ordered_categories(True) if kind == "phrases" \
            else self.ordered_word_groups(True)
        known = [c["id"] for c in current]
        unknown = [x for x in order if x not in known]
        if unknown:
            raise VocabError(f"unknown {kind} category ids: {unknown}")
        # Ids left out keep their relative order at the end.
        new = list(order) + [x for x in known if x not in order]
        self.profile["category_order" if kind == "phrases" else "word_group_order"] = new
        self.save_profile()
        self._index()

    def category_set_hidden(self, cat_id: Any, hidden: Any) -> None:
        if not any(c["id"] == cat_id for c in self.all_categories() + self.all_word_groups()):
            raise VocabError(f"unknown category: {cat_id!r}")
        self.set_hidden(cat_id, hidden)

    def phrase_add(self, text: Any, category: Any = None,
                   tokens: Optional[list[str]] = None) -> str:
        text = self._text(text, "text", 200)
        if category is None:
            category = "cat.saved"
        elif not (category == "cat.saved" or any(c["id"] == category
                                                 for c in self.all_categories())):
            raise VocabError(f"unknown category: {category!r}")
        if tokens is None:
            tokens = self.tokenize(text)
        new_id = S.unique_id("s.", text, self.by_id.keys())
        self.saved.append({
            "id": new_id, "text": text, "speech": text, "category": category,
            "icon": "⭐", "priority": 90, "tokens": tokens, "legacy_id": None,
            "urgent": False, "user_defined": True, "hidden": False, "created": utc_now(),
        })
        self.save_saved()
        self._index()
        return new_id

    def phrase_delete(self, phrase_id: Any) -> None:
        self._require(phrase_id)
        if not (isinstance(phrase_id, str) and phrase_id.startswith("s.")):
            raise VocabError("only saved phrases (s.*) can be deleted; hide built-in phrases")
        self.saved = [p for p in self.saved if p["id"] != phrase_id]
        self.save_saved()
        self._index()

    def set_consent(self, store_history: Any = None, learn_from_history: Any = None) -> None:
        for name, val in (("store_history", store_history),
                          ("learn_from_history", learn_from_history)):
            if val is not None and not isinstance(val, bool):
                raise VocabError(f"{name} must be true or false")
        if store_history is not None:
            self.consent["store_history"] = store_history
        if learn_from_history is not None:
            self.consent["learn_from_history"] = learn_from_history
        self.save_profile()

    # ---------------------------------------------------------- history
    def add_history(self, text: str, source: str, ref_id: Optional[str],
                    tokens: Optional[list[str]]) -> Optional[dict]:
        if not self.consent.get("store_history"):
            return None
        n = 1 + max((int(h["id"].split(".")[-1]) for h in self.history
                     if str(h.get("id", "")).startswith("h.")
                     and h["id"].split(".")[-1].isdigit()), default=0)
        entry = {"id": f"h.{n}", "text": text, "source": source, "ts": utc_now(),
                 "ref_id": ref_id, "tokens": tokens}
        self.history.append(entry)
        S.append_jsonl(self.dir / "history.jsonl", entry)
        return entry

    def recent_history(self, limit: int = HISTORY_MAX_EVENT) -> list[dict]:
        return list(reversed(self.history[-limit:]))

    def history_entry(self, hid: str) -> Optional[dict]:
        return next((h for h in self.history if h.get("id") == hid), None)

    def clear_history(self) -> None:
        self.history = []
        (self.dir / "history.jsonl").write_text("", encoding="utf-8")

    def save_user_model(self, model: dict) -> None:
        self.user_model = model
        S.atomic_write_json(self.dir / "user_model.json", model)

    # ------------------------------------------------------------ events
    def vocabulary_event(self) -> dict:
        return {
            "categories": self.ordered_categories(include_hidden=True),
            "word_groups": self.ordered_word_groups(include_hidden=True),
            "words": self.words(),
            "phrases": self.phrases(),
            "saved": self.saved_phrases(),
        }

    def settings_event(self) -> dict:
        return {
            "settings": copy.deepcopy(self.settings),
            "consent": copy.deepcopy(self.consent),
            "category_order": [c["id"] for c in self.ordered_categories(True)],
            "word_group_order": [c["id"] for c in self.ordered_word_groups(True)],
        }

    def history_event(self) -> dict:
        return {"entries": [{"id": h["id"], "text": h["text"], "source": h["source"],
                             "ts": h["ts"]} for h in self.recent_history()]}
