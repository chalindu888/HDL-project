"""Export the optional FPGA next-word table (docs/vocabulary-model.md section 5).

* shared/model/fpga_word_index.json : the 64 most frequent word ids in the
  SYNTHETIC training data (``<s>`` excluded, ties by id). List position is
  the FPGA word index 0-63.
* rtl/mem/pred_top3.mem : 64 lines, each exactly 6 upper-case hex digits
  ``AABBCC`` = FPGA indices of the top-3 next words for that word, from the
  BIGRAM counts restricted to the 64-word set. The word itself is excluded
  (the predictor never repeats the last token), ties are broken by id, and
  ``FF`` fills the slots when fewer than three followers were observed. No
  backoff is applied. No comments, so ``$readmemh`` reads it cleanly.
* shared/model/fpga_pred_reference.json : the same table as word ids, for the
  backend and tests to cross-check FPGA PREDICT_RESULT answers.

Usage:  python ml/export_fpga.py [--model shared/model/ngram_model.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ML_DIR = Path(__file__).resolve().parent
REPO = ML_DIR.parent
sys.path.insert(0, str(ML_DIR))

from intellicomm_ml.predictor import BOS  # noqa: E402

DEFAULT_MODEL = REPO / "shared" / "model" / "ngram_model.json"
INDEX_OUT = REPO / "shared" / "model" / "fpga_word_index.json"
MEM_OUT = REPO / "rtl" / "mem" / "pred_top3.mem"
REF_OUT = REPO / "shared" / "model" / "fpga_pred_reference.json"
N_WORDS = 64
TOP = 3
NONE = 0xFF


def top_words(model: dict, n: int = N_WORDS) -> list[str]:
    counts = [(c, w) for w, c in model["unigram"].items() if w != BOS and c > 0]
    counts.sort(key=lambda t: (-t[0], t[1]))
    return [w for _, w in counts[:n]]


def build_table(model: dict, index: list[str]) -> list[list[str]]:
    allowed = set(index)
    table = []
    for w in index:
        row = model["bigram"].get(w, {})
        nxt = [(c, v) for v, c in row.items() if v in allowed and v != w and c > 0]
        nxt.sort(key=lambda t: (-t[0], t[1]))
        table.append([v for _, v in nxt[:TOP]])
    return table


def mem_lines(table: list[list[str]], index: list[str]) -> list[str]:
    pos = {w: i for i, w in enumerate(index)}
    lines = []
    for row in table:
        vals = [pos[v] for v in row] + [NONE] * (TOP - len(row))
        lines.append("".join(f"{v:02X}" for v in vals))
    return lines


def export(model: dict, index_out=INDEX_OUT, mem_out=MEM_OUT, ref_out=REF_OUT):
    index = top_words(model)
    if len(index) != N_WORDS:
        raise SystemExit(f"need {N_WORDS} seen words, model has {len(index)}")
    table = build_table(model, index)
    lines = mem_lines(table, index)
    for p in (index_out, mem_out, ref_out):
        Path(p).parent.mkdir(parents=True, exist_ok=True)
    with open(index_out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(index, f, indent=1)
        f.write("\n")
    with open(mem_out, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    ref = {
        "format": "intellicomm-fpga-pred-v1",
        "synthetic_training_data": True,
        "method": "top-3 next words by observed bigram count within the 64-word set; "
                  "self excluded; ties by id; FF = none; no backoff",
        "model_trained": model.get("trained"),
        "index": index,
        "table": {w: {"fpga_index": i, "next": table[i], "next_fpga": lines[i]}
                  for i, w in enumerate(index)},
    }
    with open(ref_out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(ref, f, indent=1)
        f.write("\n")
    return index, table, lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    args = ap.parse_args(argv)
    with open(args.model, encoding="utf-8") as f:
        model = json.load(f)
    index, table, lines = export(model)
    full = sum(1 for r in table if len(r) == TOP)
    print(f"wrote {INDEX_OUT}, {MEM_OUT} ({len(lines)} lines), {REF_OUT}; "
          f"{full}/{len(lines)} rows have 3 predictions, "
          f"{sum(1 for r in table if not r)} rows have none")


if __name__ == "__main__":
    main()
