"""Frequency (unigram) baseline: ranks words by training count, ignoring context.

Same ``predict`` signature as NgramPredictor so evaluate.py can swap them.
Like the real predictor it never returns ``<s>`` or the last context token,
and ties are broken by id.
"""
from __future__ import annotations

import heapq
import json
from pathlib import Path

from intellicomm_ml.predictor import BOS, Suggestion


class FrequencyBaseline:
    def __init__(self, unigram: dict[str, int], vocab: list[str]):
        self.unigram = {w: c for w, c in unigram.items() if w != BOS}
        self.vocab = [w for w in vocab if w != BOS]
        self._total = float(sum(self.unigram.values())) or 1.0

    @classmethod
    def from_model(cls, model: dict) -> "FrequencyBaseline":
        return cls(model["unigram"], model["vocab"])

    @classmethod
    def load(cls, path) -> "FrequencyBaseline":
        with open(Path(path), encoding="utf-8") as f:
            return cls.from_model(json.load(f))

    def predict(self, context, k=3, candidates=None, user_model=None):
        if k <= 0:
            return []
        ctx = [t for t in (context or []) if t != BOS]
        cands = set(self.vocab if candidates is None else candidates)
        cands.discard(BOS)
        if ctx:
            cands.discard(ctx[-1])
        scored = [(self.unigram.get(w, 0) / self._total, w) for w in cands]
        top = heapq.nsmallest(k, scored, key=lambda t: (-t[0], t[1]))
        total = sum(s for s, _ in top)
        if total <= 0:
            return [Suggestion(w, 1.0 / len(top), "unigram") for _, w in top]
        return [Suggestion(w, s / total, "unigram") for s, w in top]
