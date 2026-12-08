"""Next-word prediction for the IntelliComm 2.0 sentence builder.

Implements the API in docs/vocabulary-model.md section 4. Standard library
only, so the backend can import it without extra packages.

The model is a trigram model with "stupid backoff" (Brants et al., 2007)
trained on SYNTHETIC sentences (see ml/generate_dataset.py). It only ranks
next-word candidates; it does not infer emotions, health or any other
characteristic of the person using it. Predictions are shown as suggestions
and are never inserted or spoken automatically (contracts-events section 6).

Personalisation: ``update_user_model`` is a pure function that returns a new
count dictionary. The backend must call it ONLY when the profile has
``consent.learn_from_history`` set to true (it is off by default). The user
model stays on the device, in the user's profile folder; it is plain counts
that a user or caregiver can view and reset (``empty_user_model``).
"""
from __future__ import annotations

import copy
import heapq
import json
from dataclasses import dataclass
from pathlib import Path

BOS = "<s>"
MODEL_FORMAT = "intellicomm-ngram-v1"
USER_MODEL_FORMAT = "intellicomm-user-v1"

# Pseudo-count given to words the model has never seen (e.g. personal "u.*"
# words). It is a fraction of one observation, so such words rank below every
# word that was seen, unless the user model lifts them.
UNKNOWN_PSEUDO_COUNT = 0.5
# Weight of the user model: lambda = n / (n + USER_HALF_WEIGHT_TOKENS), capped.
USER_HALF_WEIGHT_TOKENS = 50.0
USER_MAX_WEIGHT = 0.5
# Inside the user model: share of the user bigram vs user unigram estimate.
USER_BIGRAM_SHARE = 0.7


@dataclass
class Suggestion:
    id: str
    score: float   # 0..1, normalised over the returned candidates
    source: str    # "trigram" | "bigram" | "unigram" | "user" | "phrase"


def _strip_bos(context) -> list[str]:
    return [t for t in (context or []) if t != BOS]


def _normalise(ranked: list[tuple[float, str, str]]) -> list[Suggestion]:
    total = sum(s for s, _, _ in ranked)
    if total <= 0:
        n = len(ranked)
        return [Suggestion(i, 1.0 / n, src) for _, i, src in ranked]
    return [Suggestion(i, s / total, src) for s, i, src in ranked]


class NgramPredictor:
    """Trigram / stupid-backoff next-word predictor.

    ``max_order`` can be lowered to 2 (bigram-only) or 1 (unigram) for
    evaluation baselines; the backend uses the default (the model's order).
    """

    def __init__(self, model: dict, max_order: int | None = None):
        if model.get("format") != MODEL_FORMAT:
            raise ValueError(f"unsupported model format: {model.get('format')!r}")
        self.model = model
        self.order = int(model.get("order", 3))
        self.max_order = min(self.order, max_order or self.order)
        self.backoff = float(model.get("backoff", 0.4))
        self.unigram: dict[str, int] = model["unigram"]
        self.bigram: dict[str, dict[str, int]] = model["bigram"]
        self.trigram: dict[str, dict[str, int]] = model.get("trigram", {})
        self.vocab: list[str] = [w for w in model["vocab"] if w != BOS]
        self._vocab_set = frozenset(self.vocab)
        self._uni_total = float(sum(c for w, c in self.unigram.items() if w != BOS)) or 1.0
        self._bi_total = {k: float(sum(v.values())) for k, v in self.bigram.items()}
        self._tri_total = {k: float(sum(v.values())) for k, v in self.trigram.items()}

    # ------------------------------------------------------------------ load
    @classmethod
    def load(cls, path, max_order: int | None = None) -> "NgramPredictor":
        with open(Path(path), encoding="utf-8") as f:
            return cls(json.load(f), max_order=max_order)

    # ------------------------------------------------------------- scoring
    def _levels(self, history: list[str]):
        """Return [(counts, total, source, weight)] from highest order down."""
        levels = []
        weight = 1.0
        if self.max_order >= 3 and len(history) >= 2:
            key = f"{history[-2]} {history[-1]}"
            levels.append((self.trigram.get(key), self._tri_total.get(key, 0.0), "trigram", weight))
            weight *= self.backoff
        if self.max_order >= 2:
            key = history[-1]
            levels.append((self.bigram.get(key), self._bi_total.get(key, 0.0), "bigram", weight))
            weight *= self.backoff
        return levels, weight

    def _model_scores(self, history: list[str], cands) -> dict[str, tuple[float, str]]:
        levels, uni_weight = self._levels(history)
        uni = self.unigram
        uni_scale = uni_weight / self._uni_total
        out: dict[str, tuple[float, str]] = {}
        for w in cands:
            for counts, total, src, weight in levels:
                if counts:
                    c = counts.get(w)
                    if c:
                        out[w] = (weight * c / total, src)
                        break
            else:
                c = uni.get(w, 0) or UNKNOWN_PSEUDO_COUNT
                out[w] = (uni_scale * c, "unigram")
        return out

    @staticmethod
    def _user_scores(user_model: dict | None, last: str, cands) -> tuple[float, dict[str, float]]:
        """Return (lambda, {word: P_user(word | last)})."""
        if not user_model:
            return 0.0, {}
        uni = user_model.get("unigram") or {}
        n = float(sum(uni.values()))
        if n <= 0:
            return 0.0, {}
        lam = min(USER_MAX_WEIGHT, n / (n + USER_HALF_WEIGHT_TOKENS))
        bi = (user_model.get("bigram") or {}).get(last) or {}
        bi_total = float(sum(bi.values()))
        share = USER_BIGRAM_SHARE if bi_total > 0 else 0.0
        out = {}
        for w in cands:
            p = (1.0 - share) * uni.get(w, 0) / n
            if share:
                p += share * bi.get(w, 0) / bi_total
            if p > 0:
                out[w] = p
        return lam, out

    def score_candidates(self, context: list[str], candidates=None,
                         user_model: dict | None = None) -> list[tuple[float, str, str]]:
        """Score every allowed candidate: list of (score, id, source), unsorted.

        Scores are a probability-like distribution over the allowed
        candidates (they sum to 1 before ranking/truncation).
        """
        ctx = _strip_bos(context)
        history = [BOS] + ctx
        last = history[-1]
        if candidates is None:
            cands = set(self._vocab_set)
            if user_model:
                cands.update(w for w in (user_model.get("unigram") or {}) if w)
        else:
            cands = set(candidates)
        cands.discard(BOS)
        cands.discard(last)
        if not cands:
            return []
        model = self._model_scores(history, cands)
        z = sum(s for s, _ in model.values()) or 1.0
        lam, user = self._user_scores(user_model, last, cands)
        result = []
        for w, (s, src) in model.items():
            m = (1.0 - lam) * s / z
            u = lam * user.get(w, 0.0)
            if u > m:
                src = "user"
            result.append((m + u, w, src))
        return result

    # ------------------------------------------------------------ public API
    def predict(self, context: list[str], k: int = 3, candidates: set[str] | None = None,
                user_model: dict | None = None) -> list["Suggestion"]:
        """Top-k next words. Never returns ``<s>`` or the last context token.

        ``context`` is the sentence so far as word ids; a leading ``<s>`` is
        optional (it is added if missing). ``candidates`` restricts the
        answer to these ids (e.g. the visible, non-hidden words); ids the
        model does not know are kept and scored from ``user_model`` plus a
        small prior. Ties are broken by id, so results are deterministic.
        """
        if k <= 0:
            return []
        scored = self.score_candidates(context, candidates, user_model)
        top = heapq.nsmallest(k, scored, key=lambda t: (-t[0], t[1]))
        return _normalise(top)

    def suggest_phrases(self, context: list[str], phrases: list[dict], k: int = 2) -> list["Suggestion"]:
        """Phrases whose ``tokens`` start with ``context`` and have more tokens left.

        Ranked by the model score of the phrase's next token, weighted by the
        phrase priority; ties by id. Hidden phrases and phrases without
        tokens are skipped. Returns [] for an empty context.
        """
        ctx = _strip_bos(context)
        if not ctx or k <= 0:
            return []
        n = len(ctx)
        matches = []
        for p in phrases or []:
            toks = p.get("tokens")
            if p.get("hidden") or not toks or len(toks) <= n or list(toks[:n]) != ctx:
                continue
            matches.append(p)
        if not matches:
            return []
        history = [BOS] + ctx
        nexts = {p["tokens"][n] for p in matches}
        model = self._model_scores(history, nexts)
        scored = []
        seen = set()
        for p in matches:
            if p["id"] in seen:
                continue
            seen.add(p["id"])
            prio = float(p.get("priority", 50))
            weight = 0.5 + max(0.0, min(100.0, prio)) / 200.0
            scored.append((model[p["tokens"][n]][0] * weight, p["id"], "phrase"))
        top = heapq.nsmallest(k, scored, key=lambda t: (-t[0], t[1]))
        return _normalise(top)

    # ------------------------------------------------------- personalisation
    @staticmethod
    def empty_user_model() -> dict:
        """A new, empty on-device user model (plain counts)."""
        return {"format": USER_MODEL_FORMAT, "unigram": {}, "bigram": {},
                "sentences": 0, "tokens": 0}

    @staticmethod
    def update_user_model(user_model: dict, tokens: list[str]) -> dict:
        """Return a NEW user model with one spoken sentence added. Pure.

        Call only when ``consent.learn_from_history`` is true. The input is
        not modified.
        """
        new = copy.deepcopy(user_model) if user_model else NgramPredictor.empty_user_model()
        for key, default in NgramPredictor.empty_user_model().items():
            new.setdefault(key, copy.deepcopy(default))
        toks = _strip_bos(tokens)
        if not toks:
            return new
        uni, bi = new["unigram"], new["bigram"]
        prev = BOS
        for t in toks:
            uni[t] = uni.get(t, 0) + 1
            row = bi.setdefault(prev, {})
            row[t] = row.get(t, 0) + 1
            prev = t
        new["sentences"] = int(new.get("sentences", 0)) + 1
        new["tokens"] = int(new.get("tokens", 0)) + len(toks)
        return new
