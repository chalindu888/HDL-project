import json
import sys
from pathlib import Path

import pytest

ML_DIR = Path(__file__).resolve().parents[1]
REPO = ML_DIR.parent
if str(ML_DIR) not in sys.path:
    sys.path.insert(0, str(ML_DIR))

MODEL_PATH = REPO / "shared" / "model" / "ngram_model.json"


@pytest.fixture(scope="session")
def model_path():
    if not MODEL_PATH.exists():
        pytest.skip("model not generated; run python ml/run_all.py")
    return MODEL_PATH


@pytest.fixture(scope="session")
def model(model_path):
    with open(model_path, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="session")
def predictor(model_path):
    from intellicomm_ml.predictor import NgramPredictor
    return NgramPredictor.load(model_path)


@pytest.fixture(scope="session")
def vocab():
    from intellicomm_ml.vocab import Vocabulary
    return Vocabulary.load()


@pytest.fixture(scope="session")
def word_ids(vocab):
    return set(vocab.ids())
