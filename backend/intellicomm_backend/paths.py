"""Repository paths, resolved from this file so the backend works from any cwd."""

from __future__ import annotations

import os
from pathlib import Path

# backend/intellicomm_backend/paths.py -> parents[2] is the repository root.
REPO_ROOT = Path(os.environ.get("INTELLICOMM_ROOT") or Path(__file__).resolve().parents[2])
SHARED_DIR = REPO_ROOT / "shared"
VOCAB_DIR = SHARED_DIR / "vocabulary"
SHARED_PROFILES_DIR = SHARED_DIR / "profiles"
CATALOGUE_FILE = SHARED_DIR / "catalogue" / "messages.json"
MODEL_FILE = SHARED_DIR / "model" / "ngram_model.json"
ML_DIR = REPO_ROOT / "ml"
DEFAULT_DATA_DIR = REPO_ROOT / "data"
