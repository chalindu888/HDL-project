"""Word and phrase suggestions.

Uses Agent 4's ``intellicomm_ml.predictor.NgramPredictor`` when it can be
imported and ``shared/model/ngram_model.json`` loads. Otherwise a built-in
``FallbackRanker`` gives suggestions with the same shape: bigram counts
taken from the default phrases' token lists, then word priority.

Rules enforced here whatever the predictor returns:
* only candidate (visible) word IDs are returned
* never the last token, never "<s>"
* the personal user model is passed only when consent allows (the caller
  decides; see Controller)
Suggestions are never inserted or spoken automatically.
"""

from __future__ import annotations

import logging
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from .paths import ML_DIR, MODEL_FILE

log = logging.getLogger(__name__)

BOS = "<s>"


@dataclass
class Suggestion:  # same shape as intellicomm_ml.predictor.Suggestion
    id: str
    score: float
    source: str


class FallbackRanker:
    """Small built-in ranker used when the n-gram model is unavailable."""

    name = "fallback-frequency"
    synthetic = False

    def __init__(self, phrases: list[dict], words: list[dict]):
        self.bigram: dict[str, Counter] = defaultdict(Counter)
        self.unigram: Counter = Counter()
        for p in phrases:
            toks = p.get("tokens") or []
            prev = BOS
            for t in toks:
                self.bigram[prev][t] += 1
                self.unigram[t] += 1
                prev = t
        self.priority = {w["id"]: int(w.get("priority", 0)) for w in words}

    def predict(self, context, k=3, candidates=None, user_model=None):
        last = context[-1] if context else BOS
        cands = candidates if candidates is not None else set(self.priority)
        user_counts = (user_model or {}).get("bigram", {}).get(last, {}) if user_model else {}
        scored = []
        for wid in cands:
            if wid == last or wid == BOS:
                continue
            s = (10.0 * self.bigram[last][wid] + 5.0 * float(user_counts.get(wid, 0))
                 + 0.5 * self.unigram[wid] + self.priority.get(wid, 0) / 100.0)
            src = "bigram" if self.bigram[last][wid] else ("user" if user_counts.get(wid)
                                                           else "unigram")
            scored.append((s, wid, src))
        scored.sort(key=lambda x: (-x[0], x[1]))
        top = scored[:k]
        total = sum(s for s, _, _ in top) or 1.0
        return [Suggestion(wid, round(s / total, 4), src) for s, wid, src in top]

    def suggest_phrases(self, context, phrases, k=2):
        if not context:
            return []
        n = len(context)
        hits = [p for p in phrases
                if (p.get("tokens") or [])[:n] == list(context) and len(p["tokens"]) > n]
        hits.sort(key=lambda p: -int(p.get("priority", 0)))
        hits = hits[:k]
        return [Suggestion(p["id"], round(1.0 / len(hits), 4), "phrase") for p in hits]

    @staticmethod
    def empty_user_model() -> dict:
        return {"format": "intellicomm-user-v1", "unigram": {}, "bigram": {}}

    @staticmethod
    def update_user_model(user_model: dict, tokens: list[str]) -> dict:
        m = {"format": user_model.get("format", "intellicomm-user-v1"),
             "unigram": dict(user_model.get("unigram", {})),
             "bigram": {k: dict(v) for k, v in user_model.get("bigram", {}).items()}}
        prev = BOS
        for t in tokens:
            m["unigram"][t] = m["unigram"].get(t, 0) + 1
            m["bigram"].setdefault(prev, {})
            m["bigram"][prev][t] = m["bigram"][prev].get(t, 0) + 1
            prev = t
        return m


def load_ngram_predictor(model_path: Path = MODEL_FILE) -> Optional[Any]:
    """Try to import and load Agent 4's predictor. Returns None on any failure."""
    if str(ML_DIR) not in sys.path:
        sys.path.insert(0, str(ML_DIR))
    try:
        from intellicomm_ml.predictor import NgramPredictor  # type: ignore
    except Exception as exc:  # ImportError or anything raised at import time
        log.warning("n-gram predictor not importable (%s); using fallback ranker", exc)
        return None
    try:
        return NgramPredictor.load(str(model_path))
    except Exception as exc:
        log.warning("cannot load model %s (%s); using fallback ranker", model_path, exc)
        return None


def _model_info(p: Any) -> dict:
    if isinstance(p, FallbackRanker):
        return {"name": p.name, "synthetic": False}
    name = getattr(p, "name", None) or "ngram"
    synthetic = getattr(p, "synthetic_training_data", None)
    if synthetic is None:
        synthetic = getattr(p, "synthetic", True)
    return {"name": str(name), "synthetic": bool(synthetic)}


class PredictionService:
    def __init__(self, predictor: Any = None, phrases: Optional[list[dict]] = None,
                 words: Optional[list[dict]] = None):
        """``predictor``: an object with the NgramPredictor API, or None to
        use the fallback ranker built from ``phrases`` / ``words``."""
        self.fallback = FallbackRanker(phrases or [], words or [])
        self.predictor = predictor if predictor is not None else self.fallback

    @property
    def model_info(self) -> dict:
        return _model_info(self.predictor)

    def _call(self, method: str, *args, **kwargs):
        try:
            return getattr(self.predictor, method)(*args, **kwargs)
        except Exception:
            log.exception("predictor.%s failed; using fallback", method)
            return getattr(self.fallback, method)(*args, **kwargs)

    def words(self, tokens: list[str], candidates: set[str], k: int,
              user_model: Optional[dict]) -> list[dict]:
        if not candidates or k <= 0:
            return []
        context = [BOS] + list(tokens)
        raw = self._call("predict", context, k=k, candidates=set(candidates),
                         user_model=user_model) or []
        last = tokens[-1] if tokens else None
        out = []
        for s in raw:
            sid = getattr(s, "id", None)
            if sid in candidates and sid != last and sid != BOS and \
                    all(o["id"] != sid for o in out):
                out.append({"id": sid, "score": float(getattr(s, "score", 0.0)),
                            "source": str(getattr(s, "source", "unigram"))})
        return out[:k]

    def phrases(self, tokens: list[str], phrases: list[dict], k: int) -> list[dict]:
        if not tokens or k <= 0:
            return []
        usable = [p for p in phrases if p.get("tokens")]
        raw = self._call("suggest_phrases", list(tokens), usable, k=k) or []
        ids = {p["id"] for p in usable}
        out = []
        for s in raw:
            sid = getattr(s, "id", None)
            if sid in ids and all(o["id"] != sid for o in out):
                out.append({"id": sid, "score": float(getattr(s, "score", 0.0))})
        return out[:k]

    def empty_user_model(self) -> dict:
        return self._call("empty_user_model")

    def update_user_model(self, user_model: Optional[dict], tokens: list[str]) -> dict:
        base = user_model if user_model is not None else self.empty_user_model()
        return self._call("update_user_model", base, list(tokens))
