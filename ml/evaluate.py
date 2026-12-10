"""Evaluate word prediction on the held-out SYNTHETIC test set.

Outputs shared/model/evaluation.json and docs/ml-evaluation.md.

Metrics (per word position of each test sentence, context = words before it):
  top-1, top-3, top-4 accuracy and MRR (rank of the true next word among all
  365 built-in words) for: trigram (stupid backoff), bigram-only, and a
  frequency (unigram) baseline.

Scanning-efficiency ESTIMATE (a model, not a user study): the sentence
builder page of docs/contracts-events.md section 5 is simulated with the
timing below. See ``scan_cost_sentence`` for every assumption.

Usage:  python ml/evaluate.py [--model ...] [--corpus ...]
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import sys
import time
from pathlib import Path

ML_DIR = Path(__file__).resolve().parent
REPO = ML_DIR.parent
sys.path.insert(0, str(ML_DIR))

from baselines import FrequencyBaseline  # noqa: E402
from generate_dataset import DEFAULT_OUT as DEFAULT_CORPUS, read_jsonl  # noqa: E402
from intellicomm_ml.predictor import NgramPredictor  # noqa: E402
from intellicomm_ml.vocab import REPO_ROOT, load_word_groups, load_words  # noqa: E402

DEFAULT_MODEL = REPO / "shared" / "model" / "ngram_model.json"
DEFAULT_JSON = REPO / "shared" / "model" / "evaluation.json"
DEFAULT_DOC = REPO / "docs" / "ml-evaluation.md"
SAMPLE_PROFILE = REPO_ROOT / "shared" / "profiles" / "sample"

# Scanning model constants (sample profile defaults).
SCAN_PERIOD_S = 1.5
FIRST_ITEM_DWELL_S = 1.5 * SCAN_PERIOD_S   # 2.25 s
ITEMS_PER_GROUP = 6
SUGGESTIONS = 4          # word predictions in the builder "Suggestions" group
NAV_SUGGESTIONS = 3      # suggestions in the Nav group of a words:<wg> page
N_ACTIONS = 6            # Speak, Undo, Delete word, Clear, Save phrase, Home


# ----------------------------------------------------------------- metrics
def rank_of(predictor, context, target, candidates) -> int | None:
    """1-based rank of target in the full ranking (None if not rankable)."""
    ranked = predictor.predict(context, k=len(candidates), candidates=candidates)
    for i, s in enumerate(ranked, 1):
        if s.id == target:
            return i
    return None


def accuracy_metrics(predictor, sentences, candidates) -> dict:
    n = top1 = top3 = top4 = 0
    rr = 0.0
    for toks in sentences:
        for i, target in enumerate(toks):
            r = rank_of(predictor, toks[:i], target, candidates)
            n += 1
            if r is not None:
                top1 += r == 1
                top3 += r <= 3
                top4 += r <= 4
                rr += 1.0 / r
    return {"positions": n, "top1": top1 / n, "top3": top3 / n, "top4": top4 / n, "mrr": rr / n}


# --------------------------------------------------------- scanning model
def select_time(position: int) -> float:
    """Seconds from the start of a scan level until the item at ``position`` (0-based)
    is selected. Assumes the press lands at the END of the item's highlight
    window (pessimistic, same for both conditions) and no missed items."""
    return FIRST_ITEM_DWELL_S + position * SCAN_PERIOD_S


class BuilderLayout:
    """Static layout of the builder and words:<wg> pages (sample profile order)."""

    def __init__(self, words: list[dict], word_group_order: list[str]):
        self.wg_order = list(word_group_order)
        self.word_group_of: dict[str, str] = {}
        self.words_in_group: dict[str, list[str]] = {g: [] for g in self.wg_order}
        order = {w["id"]: i for i, w in enumerate(words)}
        for w in sorted(words, key=lambda w: (-w.get("priority", 0), order[w["id"]])):
            if w.get("hidden"):
                continue
            g = w["category"]
            self.word_group_of[w["id"]] = g
            self.words_in_group.setdefault(g, []).append(w["id"])
        # word groups on the builder page, 6 per scan group
        self.wg_pos = {g: divmod(i, ITEMS_PER_GROUP) for i, g in enumerate(self.wg_order)}
        # position of each word on its words:<wg> page (group 0 is Nav)
        self.word_pos = {}
        for g, ids in self.words_in_group.items():
            for i, wid in enumerate(ids):
                chunk, item = divmod(i, ITEMS_PER_GROUP)
                self.word_pos[wid] = (chunk + 1, item)


def scan_cost_sentence(tokens, layout: BuilderLayout, predictor=None, candidates=None):
    """Estimated (selections, seconds, builder_hits, nav_hits) to build and speak one sentence.

    Builder page groups, in scan order: [Suggestions (4 predictions) if a
    predictor is used] + Actions (6) + word-group groups (6 word groups each,
    in word_group_order). A word is entered either
      * from Suggestions: 2 selections (group, item), or
      * via its word group: builder group + word-group item, then on the
        words:<wg> page the word's group + item (4 selections). Group 0 of
        that page is Nav (Back, plus up to 3 suggestions from this word group
        when a predictor is used); if the word is among those suggestions it
        is taken from Nav instead.
    After each word the user is back on the builder
    (return_to_builder_after_word). Finally Speak = Actions group + item 0.
    Phrase completions, errors, missed items and scan loops are not modelled.
    """
    sel = 0
    secs = 0.0
    builder_hits = nav_hits = 0
    shift = 1 if predictor is not None else 0
    for i, w in enumerate(tokens):
        ctx = tokens[:i]
        if predictor is not None:
            sug = [s.id for s in predictor.predict(ctx, k=SUGGESTIONS, candidates=candidates)]
            if w in sug:
                sel += 2
                secs += select_time(0) + select_time(sug.index(w))
                builder_hits += 1
                continue
        g = layout.word_group_of[w]
        bgroup, bitem = layout.wg_pos[g]
        sel += 2
        secs += select_time(shift + 1 + bgroup) + select_time(bitem)
        if predictor is not None:
            group_cands = set(layout.words_in_group[g]) & set(candidates)
            nav = [s.id for s in predictor.predict(ctx, k=NAV_SUGGESTIONS, candidates=group_cands)]
            if w in nav:
                sel += 2
                secs += select_time(0) + select_time(1 + nav.index(w))
                nav_hits += 1
                continue
        wgroup, witem = layout.word_pos[w]
        sel += 2
        secs += select_time(wgroup) + select_time(witem)
    # Speak
    sel += 2
    secs += select_time(shift) + select_time(0)
    return sel, secs, builder_hits, nav_hits


def scanning_estimate(sentences, layout, predictor, candidates) -> dict:
    sels, times = [], []
    hits = nav = words = 0
    for toks in sentences:
        s, t, h, n = scan_cost_sentence(toks, layout, predictor, candidates)
        sels.append(s)
        times.append(t)
        hits += h
        nav += n
        words += len(toks)
    out = {"sentences": len(sentences), "words": words,
           "avg_selections_per_sentence": statistics.fmean(sels),
           "avg_seconds_per_sentence": statistics.fmean(times),
           "median_seconds_per_sentence": statistics.median(times)}
    if predictor is not None:
        out["prediction_acceptance_rate_top4"] = hits / words
        out["word_page_nav_suggestion_rate"] = nav / words
    return out


# ----------------------------------------------------------------- latency
def measure_latency(predictor, contexts, candidates, user_model=None, repeats=3) -> dict:
    times = []
    for _ in range(repeats):
        for ctx in contexts:
            t0 = time.perf_counter()
            predictor.predict(ctx, k=4, candidates=candidates, user_model=user_model)
            times.append((time.perf_counter() - t0) * 1000.0)
    times.sort()
    return {"calls": len(times), "candidates": len(candidates),
            "mean_ms": statistics.fmean(times), "p95_ms": times[int(0.95 * (len(times) - 1))],
            "max_ms": times[-1]}


# ----------------------------------------------------------------- report
def pct(x):
    return f"{100.0 * x:.1f}%"


def render_markdown(res: dict) -> str:
    acc = res["accuracy"]
    sc = res["scanning_estimate"]
    lat = res["latency"]
    c = res["corpus"]
    L = []
    a = L.append
    a("# IntelliComm 2.0 word prediction: evaluation (synthetic data)")
    a("")
    a("> **All numbers on this page come from held-out SYNTHETIC data and a model of the")
    a("> scanning interface. They are not results from real users.** The corpus is")
    a("> generated from templates (`ml/generate_dataset.py`); no real person's messages were")
    a("> used. Real-user accuracy is unknown until a consented user study is done.")
    a("")
    a("Generated by `python ml/evaluate.py` (part of `python ml/run_all.py`). Machine-readable")
    a("copy: `shared/model/evaluation.json`.")
    a("")
    a("## 1. What the model does and does not do")
    a("")
    a("- It ranks **next-word candidates** for the sentence builder. Nothing else.")
    a("- It does not infer emotions, health conditions or any private characteristic. Words")
    a("  such as `pain` or `sad` are just vocabulary items to rank.")
    a("- Predictions are shown in the **Suggestions** group; they are never inserted or spoken")
    a("  automatically (docs/contracts-events.md section 6).")
    a("- Model: trigram counts with stupid backoff (factor 0.4) over word ids, unigram floor;")
    a("  personal (`u.*`) words get a small prior (0.5 pseudo-count) and are never dropped.")
    a("")
    a("## 2. Synthetic corpus and split")
    a("")
    a(f"- Seed `{c['seed']}`; {c['templates']} templates over 8 domains plus `open` sentence")
    a("  construction, plus the token sequences of the 107 default phrases (always in train).")
    a(f"- Sentences: **{c['sentences']}** (train {c['train_sentences']}, test {c['test_sentences']}).")
    a(f"  Untokenizable sentences dropped: {c['dropped_untokenizable']}.")
    a(f"- **Split by template**: in each domain about 20% of templates (at least one) are held out")
    a(f"  ({len(c['test_templates'])} templates). All their sentences are test sentences; test sentences")
    a(f"  whose token sequence also appears in training were removed ({c['removed_test_duplicates_of_train']}).")
    a("  So the test set measures generalisation to unseen sentence patterns built from")
    a("  familiar words, not recall of memorised sentences.")
    a(f"- Held-out templates: {', '.join('`' + t + '`' for t in c['test_templates'])}.")
    a(f"- Sentences per domain: {', '.join(f'{k} {v}' for k, v in c['by_domain'].items())}.")
    a("")
    a("## 3. Next-word accuracy (held-out synthetic test set)")
    a("")
    a(f"Candidates: all {res['candidates']} built-in words. {acc['trigram']['positions']} word positions.")
    a("")
    a("| Model | Top-1 | Top-3 | Top-4 | MRR |")
    a("|-------|------:|------:|------:|----:|")
    for name, label in (("trigram", "Trigram, stupid backoff"), ("bigram", "Bigram only"),
                        ("frequency", "Frequency baseline")):
        m = acc[name]
        a(f"| {label} | {pct(m['top1'])} | {pct(m['top3'])} | {pct(m['top4'])} | {m['mrr']:.3f} |")
    a("")
    a("## 4. Scanning-efficiency estimate (model-based, not a user study)")
    a("")
    a("The builder page from docs/contracts-events.md section 5 is simulated for every test")
    a("sentence. Assumptions:")
    a("")
    a(f"- Scan period {SCAN_PERIOD_S} s; first item of each scan level dwells {FIRST_ITEM_DWELL_S} s (1.5x).")
    a("  Group-level scanning, then item-level scanning; 6 items per group.")
    a("- Selecting item *p* (0-based) of a level costs `2.25 + 1.5 p` seconds (press at the end of")
    a("  the highlight window; no misses, no loops, no errors, user knows where every word is).")
    a("- Builder groups: **Suggestions** (4 word predictions, only with prediction) · Actions (6) ·")
    a("  word groups in `word_group_order`, 6 per group. With Suggestions present, every other group")
    a("  is one step later, so a wrong prediction costs time.")
    a("- A word not in Suggestions: builder group + word-group item, then on `words:<wg>` its group")
    a("  (after the Nav group) + item, ordered by priority. With prediction the Nav group also holds")
    a("  up to 3 suggestions from that word group, which are used if they contain the word.")
    a("- After each word the user returns to the builder; the sentence ends with Speak (2 selections).")
    a("- Phrase completions in Suggestions are **not** modelled (they could save more).")
    a("")
    a("| Condition | Selections / sentence | Est. seconds / sentence | Median s | Accepted from Suggestions (top-4) | From word-page Nav |")
    a("|-----------|---------------------:|------------------------:|---------:|------:|------:|")
    for name, label in (("none", "No prediction"), ("trigram", "Trigram"), ("bigram", "Bigram only"),
                        ("frequency", "Frequency baseline")):
        s = sc[name]
        acc4 = pct(s["prediction_acceptance_rate_top4"]) if "prediction_acceptance_rate_top4" in s else "–"
        nav = pct(s["word_page_nav_suggestion_rate"]) if "word_page_nav_suggestion_rate" in s else "–"
        a(f"| {label} | {s['avg_selections_per_sentence']:.2f} | {s['avg_seconds_per_sentence']:.1f} | "
          f"{s['median_seconds_per_sentence']:.1f} | {acc4} | {nav} |")
    t, n = sc["trigram"], sc["none"]
    a("")
    a(f"Estimated saving with the trigram model on held-out synthetic sentences: "
      f"{pct(1 - t['avg_selections_per_sentence'] / n['avg_selections_per_sentence'])} fewer selections and "
      f"{pct(1 - t['avg_seconds_per_sentence'] / n['avg_seconds_per_sentence'])} less scanning time per sentence "
      f"(average {t['words'] / t['sentences']:.2f} words per sentence). This is a model-based estimate only.")
    a("")
    a("## 5. Latency")
    a("")
    a(f"`predict(k=4)` with {lat['no_user_model']['candidates']} candidates (365 built-in + sample personal words),")
    a(f"{lat['no_user_model']['calls']} calls over test contexts, measured on {res['machine']}:")
    a("")
    a("| Case | Mean ms | p95 ms | Max ms |")
    a("|------|-------:|------:|------:|")
    for name, label in (("no_user_model", "No user model"), ("with_user_model", "With user model")):
        m = lat[name]
        a(f"| {label} | {m['mean_ms']:.3f} | {m['p95_ms']:.3f} | {m['max_ms']:.3f} |")
    a("")
    a("Target: < 5 ms per call. Timing depends on the machine; re-run `ml/evaluate.py` to measure.")
    a("")
    a("## 6. FPGA prediction table")
    a("")
    a("`ml/export_fpga.py` picks the 64 most frequent word ids in the synthetic training data")
    a("(`shared/model/fpga_word_index.json`, list position = FPGA index) and writes")
    a("`rtl/mem/pred_top3.mem`: 64 lines `AABBCC`, the top-3 next FPGA indices by **observed bigram")
    a("count** restricted to those 64 words (the word itself excluded; ties by id; `FF` = fewer than")
    a("three observed followers). `shared/model/fpga_pred_reference.json` has the same table as word")
    a("ids so the backend can check FPGA `PREDICT_RESULT` answers. No speed claim is made here.")
    a("")
    a("## 7. Personalisation (future, consent-based)")
    a("")
    a("- **Consent first.** `NgramPredictor.update_user_model(user_model, tokens)` is a pure function")
    a("  that returns new counts. The backend calls it only when the profile's")
    a("  `consent.learn_from_history` is true (off by default), and only for sentences the user")
    a("  actually spoke.")
    a("- **On-device only.** The user model is a small JSON of word and word-pair counts stored in the")
    a("  user's profile folder. It is never uploaded to a cloud service.")
    a("- **Data minimisation.** Only word-id counts are kept (unigram and bigram); no timestamps,")
    a("  no free text, no audio. Counts are used only to rank next-word suggestions.")
    a("- **View and reset.** The user or caregiver can view the counts and reset them at any time")
    a("  (replace with `NgramPredictor.empty_user_model()`); turning consent off should stop")
    a("  updates and offer to delete the stored counts.")
    a("- **Effect.** The user model is mixed in with weight `n/(n+50)` (capped at 0.5, n = tokens")
    a("  learned), so personal words such as names rise in the suggestions as they are used.")
    a("  This has been tested only for correctness on synthetic inputs, not for benefit to users.")
    a("")
    a("## 8. Limitations and later improvements")
    a("")
    a("- The corpus is synthetic and template-based; its word distribution reflects the templates")
    a("  written by the developer, not any real user. Accuracy on real communication is unknown.")
    a("- The scanning estimate ignores errors, missed items, scan loops, fatigue, phrase")
    a("  completions and learning effects; it is a rough model, not a measurement.")
    a("- Possible later improvements (no results claimed): Kneser-Ney or interpolated smoothing;")
    a("  class-based backoff using word types; a small on-device neural language model; using")
    a("  phrase completions in the efficiency model; evaluation with consented real-use data.")
    a("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--out-json", type=Path, default=DEFAULT_JSON)
    ap.add_argument("--out-doc", type=Path, default=DEFAULT_DOC)
    args = ap.parse_args(argv)

    with open(args.corpus, encoding="utf-8") as f:
        header = json.loads(f.readline())
    records = read_jsonl(args.corpus)
    test = [r["tokens"] for r in records if r["split"] == "test"]
    words = load_words()
    candidates = {w["id"] for w in words if not w.get("hidden")}

    tri = NgramPredictor.load(args.model)
    bi = NgramPredictor.load(args.model, max_order=2)
    freq = FrequencyBaseline.load(args.model)
    predictors = {"trigram": tri, "bigram": bi, "frequency": freq}

    accuracy = {name: accuracy_metrics(p, test, candidates) for name, p in predictors.items()}

    with open(SAMPLE_PROFILE / "profile.json", encoding="utf-8") as f:
        profile = json.load(f)
    layout = BuilderLayout(words, profile["word_group_order"])
    scanning = {"none": scanning_estimate(test, layout, None, candidates)}
    for name, p in predictors.items():
        scanning[name] = scanning_estimate(test, layout, p, candidates)

    with open(SAMPLE_PROFILE / "personal.json", encoding="utf-8") as f:
        personal = [w["id"] for w in json.load(f)["items"]]
    lat_cands = candidates | set(personal)
    contexts = [t[:i] for t in test[:200] for i in range(len(t))]
    um = NgramPredictor.empty_user_model()
    for toks in (["w.i", "w.want", "w.to", "w.play", "u.chess", "w.with", "u.sam"],
                 ["w.can", "w.we", "w.call", "u.grandma", "w.today"]) * 5:
        um = NgramPredictor.update_user_model(um, toks)
    latency = {"no_user_model": measure_latency(tri, contexts, lat_cands),
               "with_user_model": measure_latency(tri, contexts, lat_cands, user_model=um)}

    stats = header.get("stats", {})
    res = {
        "synthetic": True,
        "note": "Held-out SYNTHETIC data and a model-based scanning estimate. Not a user study; "
                "no real-user accuracy is claimed.",
        "model_file": "shared/model/ngram_model.json",
        "candidates": len(candidates),
        "corpus": {k: stats.get(k) for k in ("seed", "templates", "test_templates", "sentences",
                                             "train_sentences", "test_sentences",
                                             "dropped_untokenizable",
                                             "removed_test_duplicates_of_train", "by_domain")},
        "accuracy": accuracy,
        "scanning_estimate": scanning,
        "scanning_assumptions": {
            "scan_period_s": SCAN_PERIOD_S, "first_item_dwell_s": FIRST_ITEM_DWELL_S,
            "items_per_group": ITEMS_PER_GROUP, "suggestions": SUGGESTIONS,
            "nav_suggestions": NAV_SUGGESTIONS, "word_group_order": profile["word_group_order"],
            "select_time": "2.25 + 1.5*position seconds per scan level (press at end of highlight)",
            "not_modelled": ["phrase completions", "errors", "missed items / loops", "fatigue"],
            "kind": "model-based estimate, not a user study",
        },
        "latency": latency,
        "machine": f"{platform.system()} {platform.release()}, {platform.machine()}, Python {platform.python_version()}",
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out_json, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1)
        f.write("\n")
    args.out_doc.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out_doc, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_markdown(res))

    for name, m in accuracy.items():
        print(f"{name:9s} top1 {m['top1']:.3f} top3 {m['top3']:.3f} top4 {m['top4']:.3f} "
              f"MRR {m['mrr']:.3f} (n={m['positions']}, held-out synthetic)")
    for name, s in scanning.items():
        extra = (f" acceptance(top4) {s['prediction_acceptance_rate_top4']:.3f}"
                 if "prediction_acceptance_rate_top4" in s else "")
        print(f"scan[{name:9s}] selections {s['avg_selections_per_sentence']:.2f} "
              f"seconds {s['avg_seconds_per_sentence']:.1f}{extra} (model-based estimate)")
    for name, m in latency.items():
        print(f"latency[{name}] mean {m['mean_ms']:.3f} ms p95 {m['p95_ms']:.3f} ms "
              f"max {m['max_ms']:.3f} ms ({m['calls']} calls, {m['candidates']} candidates)")
    print(f"wrote {args.out_json} and {args.out_doc}")
    return res


if __name__ == "__main__":
    main()
