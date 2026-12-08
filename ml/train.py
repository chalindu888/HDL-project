"""Train the trigram / stupid-backoff model on the SYNTHETIC corpus.

Writes shared/model/ngram_model.json in the format of
docs/vocabulary-model.md section 3. Only the training split is used.

Usage:  python ml/train.py [--corpus ml/data/synthetic_corpus.jsonl]
                           [--out shared/model/ngram_model.json] [--trained YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

ML_DIR = Path(__file__).resolve().parent
REPO = ML_DIR.parent
sys.path.insert(0, str(ML_DIR))

from generate_dataset import DEFAULT_OUT as DEFAULT_CORPUS, read_jsonl  # noqa: E402
from intellicomm_ml.predictor import BOS, MODEL_FORMAT  # noqa: E402
from intellicomm_ml.vocab import load_words  # noqa: E402

DEFAULT_MODEL = REPO / "shared" / "model" / "ngram_model.json"
BACKOFF = 0.4


def _sorted(d: dict) -> dict:
    return {k: d[k] for k in sorted(d)}


def train(sentences: list[list[str]], vocab_ids: list[str], seed=None, trained: str | None = None,
          source_counts: dict | None = None) -> dict:
    uni: dict[str, int] = {}
    bi: dict[str, dict[str, int]] = {}
    tri: dict[str, dict[str, int]] = {}
    tokens = 0
    for toks in sentences:
        hist = [BOS] + list(toks)
        uni[BOS] = uni.get(BOS, 0) + 1
        for i in range(1, len(hist)):
            w = hist[i]
            uni[w] = uni.get(w, 0) + 1
            row = bi.setdefault(hist[i - 1], {})
            row[w] = row.get(w, 0) + 1
            if i >= 2:
                row = tri.setdefault(f"{hist[i - 2]} {hist[i - 1]}", {})
                row[w] = row.get(w, 0) + 1
        tokens += len(toks)
    vocab = [BOS] + list(vocab_ids)
    return {
        "format": MODEL_FORMAT,
        "synthetic_training_data": True,
        "order": 3,
        "vocab": vocab,
        "unigram": _sorted(uni),
        "bigram": {k: _sorted(v) for k, v in sorted(bi.items())},
        "trigram": {k: _sorted(v) for k, v in sorted(tri.items())},
        "backoff": BACKOFF,
        "trained": trained or _dt.date.today().isoformat(),
        "corpus": {"sentences": len(sentences), "tokens": tokens},
        "metadata": {
            "synthetic": True,
            "note": "Trained only on SYNTHETIC template-generated sentences (ml/generate_dataset.py). "
                    "Ranks next-word candidates only; infers nothing about the user.",
            "smoothing": "stupid backoff (Brants et al. 2007), unigram floor for unseen words",
            "split": "train",
            "seed": seed,
            "counts": {"unigram_types": len(uni) - (1 if BOS in uni else 0),
                       "bigram_types": sum(len(v) for v in bi.values()),
                       "trigram_types": sum(len(v) for v in tri.values())},
            **({"source": source_counts} if source_counts else {}),
        },
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--out", type=Path, default=DEFAULT_MODEL)
    ap.add_argument("--trained", default=None, help="ISO date to record (default: today)")
    args = ap.parse_args(argv)
    with open(args.corpus, encoding="utf-8") as f:
        header = json.loads(f.readline())
    seed = header.get("stats", {}).get("seed") if header.get("_header") else None
    records = read_jsonl(args.corpus)
    train_recs = [r for r in records if r["split"] == "train"]
    vocab_ids = [w["id"] for w in load_words()]
    model = train([r["tokens"] for r in train_recs], vocab_ids, seed=seed, trained=args.trained,
                  source_counts={"corpus_file": args.corpus.name, "train_sentences": len(train_recs),
                                 "test_sentences_not_used": len(records) - len(train_recs)})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(model, f, ensure_ascii=False, indent=1)
        f.write("\n")
    m = model["metadata"]["counts"]
    print(f"wrote {args.out} : {model['corpus']['sentences']} train sentences, "
          f"{model['corpus']['tokens']} tokens, {m['unigram_types']} word types seen of "
          f"{len(vocab_ids)}, {m['bigram_types']} bigram / {m['trigram_types']} trigram types")
    return model


if __name__ == "__main__":
    main()
