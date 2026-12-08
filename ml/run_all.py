"""Regenerate every ML output from scratch, reproducibly (fixed seed).

    python ml/run_all.py [--seed 20261208] [--trained YYYY-MM-DD]

Steps: generate_dataset -> train -> export_fpga -> evaluate. With the same
seed (and --trained date) the corpus, model, FPGA table and reference file
are byte-identical between runs; evaluation.json differs only in the
measured latency numbers. All data is SYNTHETIC.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ML_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ML_DIR))

import evaluate  # noqa: E402
import export_fpga  # noqa: E402
import generate_dataset  # noqa: E402
import train  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=generate_dataset.DEFAULT_SEED)
    ap.add_argument("--trained", default=None, help="ISO date stored in the model (default: today)")
    args = ap.parse_args(argv)
    print("[1/4] generate synthetic corpus")
    generate_dataset.main(["--seed", str(args.seed)])
    print("[2/4] train trigram model")
    train.main(["--trained", args.trained] if args.trained else [])
    print("[3/4] export FPGA table")
    export_fpga.main([])
    print("[4/4] evaluate on held-out synthetic test set")
    evaluate.main([])


if __name__ == "__main__":
    main()
