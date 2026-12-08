"""Page composition (contracts-events.md §5).

A page is a list of items split into scan groups. The same groups are sent
to the FPGA (SET_GROUP / SET_PAGE) and to the UI (``page`` event).

Limits: <= 255 items, <= 16 groups, groups normally hold <= 6 items. When a
list would need more than the groups that are left (e.g. 92 verbs), the
group size grows so the page still fits in 16 groups - long lists are split
into groups, never into separate pages.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .vocabulary import Vocabulary

MAX_ITEMS = 255
MAX_GROUPS = 16
GROUP_SIZE = 6
HISTORY_ON_PAGE = 12

ACTION_COLOR = "#334155"
NAV_COLOR = "#475569"
EMERGENCY_COLOR = "#DC2626"
PREDICTION_COLOR = "#0EA5E9"

PAGE_TITLES = {
    "home": "Home",
    "builder": "Build a sentence",
    "saved": "Saved phrases",
    "history": "Recent",
    "emergency": "Emergency",
    "confirm": "Speak this?",
}


@dataclass
class PageSpec:
    """Where the user is. ``parent`` is the page that BACK returns to."""

    page_id: str
    parent: Optional["PageSpec"] = None
    target: Optional[dict] = None  # confirm page: the phrase to speak / add

    @property
    def kind(self) -> str:
        return self.page_id.split(":", 1)[0]

    @property
    def arg(self) -> Optional[str]:
        return self.page_id.split(":", 1)[1] if ":" in self.page_id else None


def home_spec() -> PageSpec:
    return PageSpec("home")


def builder_spec() -> PageSpec:
    return PageSpec("builder", parent=home_spec())


@dataclass
class _PageBuf:
    groups: list[dict] = field(default_factory=list)
    items: list[dict] = field(default_factory=list)

    def add_group(self, label: str, items: list[dict]) -> None:
        if not items or len(self.groups) >= MAX_GROUPS:
            return
        room = MAX_ITEMS - len(self.items)
        items = items[:room]
        if not items:
            return
        start = len(self.items)
        for it in items:
            it = dict(it)
            it["index"] = len(self.items)
            self.items.append(it)
        self.groups.append({"label": label, "start": start, "length": len(items)})

    def add_chunked(self, label: str, items: list[dict], reserve_groups: int = 0) -> None:
        """Split ``items`` into groups of 6 (or more, if groups would run out)."""
        if not items:
            return
        groups_left = max(1, MAX_GROUPS - len(self.groups) - reserve_groups)
        size = max(GROUP_SIZE, math.ceil(len(items) / groups_left))
        chunks = [items[i:i + size] for i in range(0, len(items), size)]
        for n, chunk in enumerate(chunks):
            name = label if len(chunks) == 1 else f"{label} {n + 1}"
            self.add_group(name, chunk)


def _action(ref_id: str, label: str, icon: str = "", color: str = ACTION_COLOR) -> dict:
    return {"kind": "action", "ref_id": ref_id, "label": label, "icon": icon, "color": color}


class PageComposer:
    """Builds page dicts (without token) from a PageSpec."""

    def __init__(self, vocab: Vocabulary,
                 word_suggestions: Callable[[Optional[str], int], list[dict]],
                 phrase_suggestions: Callable[[], list[dict]]):
        """``word_suggestions(word_group_or_None, k)`` and
        ``phrase_suggestions()`` return {id, score} dicts for the current
        sentence."""
        self.vocab = vocab
        self.word_suggestions = word_suggestions
        self.phrase_suggestions = phrase_suggestions

    # ------------------------------------------------------------ items
    def _word_item(self, w: dict, kind: str = "word", score: Optional[float] = None) -> dict:
        it = {"kind": kind, "ref_id": w["id"], "label": w["text"], "icon": w.get("icon", ""),
              "color": self.vocab.color_of(w.get("category"))}
        if score is not None:
            it["score"] = round(score, 4)
        return it

    def _phrase_item(self, p: dict, kind: str = "phrase", score: Optional[float] = None) -> dict:
        color = self.vocab.color_of(p.get("category"))
        it = {"kind": kind, "ref_id": p["id"], "label": p["text"], "icon": p.get("icon", ""),
              "color": color}
        if score is not None:
            it["score"] = round(score, 4)
        return it

    def _cat_item(self, c: dict, kind: str) -> dict:
        return {"kind": kind, "ref_id": c["id"], "label": c["label"], "icon": c.get("icon", ""),
                "color": c.get("color", NAV_COLOR)}

    # ------------------------------------------------------------ pages
    def title(self, spec: PageSpec) -> str:
        if spec.kind in ("phrases", "words"):
            c = self.vocab.get(spec.arg or "")
            return c["label"] if c else spec.arg or spec.kind
        if spec.kind == "confirm" and spec.target:
            return spec.target.get("text", PAGE_TITLES["confirm"])
        return PAGE_TITLES.get(spec.kind, spec.page_id)

    def breadcrumb(self, spec: PageSpec) -> list[str]:
        chain = []
        s: Optional[PageSpec] = spec
        while s is not None and len(chain) < 10:
            chain.append(self.title(s))
            s = s.parent
        return list(reversed(chain))

    def compose(self, spec: PageSpec) -> dict:
        buf = _PageBuf()
        builder = getattr(self, "_page_" + spec.kind, None)
        if builder is None:
            raise ValueError(f"unknown page: {spec.page_id}")
        builder(spec, buf)
        if not buf.items:  # never send an empty page
            buf.add_group("Nav", [_action("act.back", "Back", "⬅️", NAV_COLOR)])
        return {"page_id": spec.page_id, "kind": spec.kind, "title": self.title(spec),
                "breadcrumb": self.breadcrumb(spec), "groups": buf.groups, "items": buf.items}

    def _page_home(self, spec: PageSpec, buf: _PageBuf) -> None:
        buf.add_group("Quick", [
            _action("act.emergency", "Emergency", "🚨", EMERGENCY_COLOR),
            _action("act.builder", "Build a sentence", "✏️"),
            _action("act.saved", "Saved phrases", "⭐"),
            _action("act.history", "Recent", "🕘"),
        ])
        cats = [self._cat_item(c, "category") for c in self.vocab.ordered_categories()]
        buf.add_group("Talk", cats[:4])
        buf.add_chunked("More", cats[4:])

    def _page_phrases(self, spec: PageSpec, buf: _PageBuf) -> None:
        buf.add_group("Nav", [_action("act.back", "Back", "⬅️", NAV_COLOR)])
        items = [self._phrase_item(p) for p in self.vocab.phrases_in_category(spec.arg or "")]
        buf.add_chunked("Phrases", items)

    def _page_confirm(self, spec: PageSpec, buf: _PageBuf) -> None:
        t = spec.target or {}
        items = [_action("act.confirm_speak", "Speak it", "🔊")]
        if t.get("tokens"):
            items.append(_action("act.add_to_sentence", "Add to sentence", "➕"))
        items.append(_action("act.cancel", "Cancel", "✖️", NAV_COLOR))
        buf.add_group("Confirm", items)

    def _page_builder(self, spec: PageSpec, buf: _PageBuf) -> None:
        sugg = []
        for s in self.word_suggestions(None, 4):
            w = self.vocab.get(s["id"])
            if w:
                sugg.append(self._word_item(w, "prediction", s["score"]))
        for s in self.phrase_suggestions():
            p = self.vocab.get(s["id"])
            if p:
                sugg.append(self._phrase_item(p, "phrase_prediction", s["score"]))
        buf.add_group("Suggestions", sugg)
        buf.add_group("Actions", [
            _action("act.speak", "Speak", "🔊"),
            _action("act.undo", "Undo", "↩️"),
            _action("act.delete_word", "Delete word", "⌫"),
            _action("act.clear", "Clear", "🧹"),
            _action("act.save_phrase", "Save phrase", "⭐"),
            _action("act.home", "Home", "🏠", NAV_COLOR),
        ])
        wgs = [self._cat_item(g, "word_group") for g in self.vocab.ordered_word_groups()]
        buf.add_chunked("Words", wgs)

    def _page_words(self, spec: PageSpec, buf: _PageBuf) -> None:
        nav = [_action("act.back", "Back to sentence", "⬅️", NAV_COLOR)]
        for s in self.word_suggestions(spec.arg, 3):
            w = self.vocab.get(s["id"])
            if w:
                nav.append(self._word_item(w, "prediction", s["score"]))
        buf.add_group("Nav", nav)
        label = self.title(spec)
        words = [self._word_item(w) for w in self.vocab.words_in_group(spec.arg or "")]
        buf.add_chunked(label, words)

    def _page_saved(self, spec: PageSpec, buf: _PageBuf) -> None:
        buf.add_group("Nav", [_action("act.back", "Back", "⬅️", NAV_COLOR)])
        buf.add_chunked("Saved", [self._phrase_item(p) for p in self.vocab.visible_saved()])

    def _page_history(self, spec: PageSpec, buf: _PageBuf) -> None:
        buf.add_group("Nav", [_action("act.back", "Back", "⬅️", NAV_COLOR)])
        items = [{"kind": "phrase", "ref_id": h["id"], "label": h["text"], "icon": "🕘",
                  "color": NAV_COLOR} for h in self.vocab.recent_history(HISTORY_ON_PAGE)]
        buf.add_chunked("Recent", items)

    def _page_emergency(self, spec: PageSpec, buf: _PageBuf) -> None:
        items = [self._phrase_item(p) for p in self.vocab.phrases_in_category("cat.emergency")]
        items.append(_action("act.emergency_clear", "Clear emergency", "✅"))
        items.append(_action("act.back", "Back", "⬅️", NAV_COLOR))
        buf.add_group("Emergency", items)


def same_layout(a: Optional[dict], b: Optional[dict]) -> bool:
    """True if two pages would scan identically and show the same tiles."""
    if a is None or b is None:
        return False
    keys = ("page_id", "groups", "items", "title")
    return all(a.get(k) == b.get(k) for k in keys)


def item_at(page: dict, index: Any) -> Optional[dict]:
    if not isinstance(index, int) or isinstance(index, bool):
        return None
    items = page.get("items", [])
    return items[index] if 0 <= index < len(items) else None
