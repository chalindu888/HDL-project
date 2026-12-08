import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
MEM = REPO / "rtl" / "mem" / "pred_top3.mem"
INDEX = REPO / "shared" / "model" / "fpga_word_index.json"
REF = REPO / "shared" / "model" / "fpga_pred_reference.json"


@pytest.fixture(scope="module")
def outputs():
    if not (MEM.exists() and INDEX.exists() and REF.exists()):
        pytest.skip("FPGA outputs not generated; run python ml/run_all.py")
    raw = MEM.read_bytes()
    with open(INDEX, encoding="utf-8") as f:
        index = json.load(f)
    with open(REF, encoding="utf-8") as f:
        ref = json.load(f)
    return raw, index, ref


def test_mem_format(outputs):
    raw, _, _ = outputs
    assert b"\r" not in raw
    text = raw.decode("ascii")
    lines = text.split("\n")
    assert lines[-1] == ""          # trailing newline
    lines = lines[:-1]
    assert len(lines) == 64
    for line in lines:
        assert re.fullmatch(r"[0-9A-F]{6}", line), line
        vals = [int(line[i:i + 2], 16) for i in (0, 2, 4)]
        for v in vals:
            assert v < 64 or v == 0xFF
        # FF only as trailing padding
        seen_ff = False
        for v in vals:
            if v == 0xFF:
                seen_ff = True
            else:
                assert not seen_ff, line


def test_index(outputs, word_ids):
    _, index, _ = outputs
    assert len(index) == 64 and len(set(index)) == 64
    assert "<s>" not in index
    assert set(index) <= word_ids


def test_reference_matches_mem(outputs, model):
    raw, index, ref = outputs
    lines = raw.decode("ascii").split("\n")[:-1]
    assert ref["synthetic_training_data"] is True
    assert ref["index"] == index
    for i, w in enumerate(index):
        row = ref["table"][w]
        assert row["fpga_index"] == i
        assert row["next_fpga"] == lines[i]
        expect = "".join(f"{index.index(v):02X}" for v in row["next"]) + "FF" * (3 - len(row["next"]))
        assert lines[i] == expect
        assert w not in row["next"]
        # every listed follower was observed after w in the training bigrams
        for v in row["next"]:
            assert model["bigram"][w][v] > 0


def test_index_is_most_frequent(outputs, model):
    _, index, _ = outputs
    counts = {w: c for w, c in model["unigram"].items() if w != "<s>"}
    min_in = min(counts[w] for w in index)
    assert all(c <= min_in for w, c in counts.items() if w not in index)
