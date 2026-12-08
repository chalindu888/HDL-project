"""Runtime storage: atomic JSON writes, JSONL history, per-profile folders.

Layout (``data_dir`` defaults to ``<repo>/data``, which is git-ignored)::

    data/profiles/<id>/profile.json        settings, consent, ordering, hidden items
    data/profiles/<id>/personal.json       personal words  (u.*)
    data/profiles/<id>/saved_phrases.json  saved phrases   (s.*)
    data/profiles/<id>/history.jsonl       spoken history, one JSON object per line
    data/profiles/<id>/user_model.json     personal prediction counts (consent only)

``shared/profiles/<id>/`` is copied on first use and never written.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Iterable, Optional

from .paths import DEFAULT_DATA_DIR, SHARED_PROFILES_DIR

log = logging.getLogger(__name__)

PROFILE_FILES = ("profile.json", "personal.json", "saved_phrases.json")
PROFILE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,47}$")


def read_json(path: Path, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return copy.deepcopy(default)
    except (OSError, json.JSONDecodeError) as exc:
        log.error("cannot read %s: %s", path, exc)
        return copy.deepcopy(default)


def atomic_write_json(path: Path, data: Any) -> None:
    """Write to a temp file in the same folder, fsync, then os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def append_jsonl(path: Path, obj: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def read_jsonl(path: Path) -> list:
    out = []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    log.warning("%s:%d: skipping corrupt line", path, n)
    except FileNotFoundError:
        pass
    return out


def slugify(text: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s[:max_len].strip("_") or "item"


def unique_id(prefix: str, text: str, existing: Iterable[str]) -> str:
    existing = set(existing)
    base = prefix + slugify(text)
    if base not in existing:
        return base
    n = 2
    while f"{base}_{n}" in existing:
        n += 1
    return f"{base}_{n}"


DEFAULT_SETTINGS = {
    # v3 defaults (contracts-events.md §7): slow, optional auto-advance.
    "scanning": {"scan_period_ms": 30000, "first_item_dwell_ms": 30000, "max_loops": 3,
                 "accept_ms": 100, "long_press_ms": 1000, "very_long_press_ms": 3000,
                 "auto_advance": True},
    "selection": {"confirm_before_speak": True, "return_to_builder_after_word": True,
                  "show_suggestions": True},
    "voice": {"enabled": True, "rate": 160, "volume": 1.0, "voice_id": None},
    "visual": {"theme": "dark-high-contrast", "font_scale": 1.25, "show_icons": True},
    "emergency": {"hold_speaks": True},
}


def blank_profile(profile_id: str, display_name: str) -> dict:
    return {
        "version": 1,
        "id": profile_id,
        "display_name": display_name,
        # Privacy-conservative defaults for a brand-new profile.
        "consent": {"store_history": False, "learn_from_history": False},
        "settings": copy.deepcopy(DEFAULT_SETTINGS),
        "category_order": [],
        "word_group_order": [],
        "hidden_items": [],
        "custom_categories": [],
    }


class ProfileStore:
    """Finds, creates and copies profile folders."""

    def __init__(self, data_dir: Optional[Path] = None,
                 shared_profiles_dir: Path = SHARED_PROFILES_DIR) -> None:
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.profiles_dir = self.data_dir / "profiles"
        self.shared_profiles_dir = Path(shared_profiles_dir)

    def exists(self, profile_id: str) -> bool:
        return ((self.profiles_dir / profile_id / "profile.json").is_file()
                or (self.shared_profiles_dir / profile_id / "profile.json").is_file())

    def profile_dir(self, profile_id: str) -> Path:
        """Return ``data/profiles/<id>``, copying it from shared/ on first use."""
        if not PROFILE_ID_RE.match(profile_id):
            raise ValueError(f"invalid profile id: {profile_id!r}")
        target = self.profiles_dir / profile_id
        if not (target / "profile.json").is_file():
            source = self.shared_profiles_dir / profile_id
            if not (source / "profile.json").is_file():
                raise KeyError(f"unknown profile: {profile_id}")
            target.mkdir(parents=True, exist_ok=True)
            for name in PROFILE_FILES:
                if (source / name).is_file():
                    shutil.copyfile(source / name, target / name)
            log.info("copied profile %s from %s", profile_id, source)
        return target

    def list_profiles(self) -> list[dict]:
        ids: set[str] = set()
        for root in (self.shared_profiles_dir, self.profiles_dir):
            if root.is_dir():
                for d in root.iterdir():
                    if (d / "profile.json").is_file():
                        ids.add(d.name)
        out = []
        for pid in sorted(ids):
            path = self.profiles_dir / pid / "profile.json"
            if not path.is_file():
                path = self.shared_profiles_dir / pid / "profile.json"
            data = read_json(path, {}) or {}
            out.append({"id": pid, "display_name": data.get("display_name", pid)})
        return out

    def create_profile(self, display_name: str, copy_from: Optional[str] = None) -> str:
        if not isinstance(display_name, str) or not display_name.strip():
            raise ValueError("display_name is required")
        existing = {p["id"] for p in self.list_profiles()}
        pid = unique_id("", display_name.strip(), existing).replace("_", "-")[:48]
        if not PROFILE_ID_RE.match(pid):
            pid = unique_id("profile-", display_name, existing).replace("_", "-")[:48]
        target = self.profiles_dir / pid
        target.mkdir(parents=True, exist_ok=False)
        if copy_from:
            src = self.profile_dir(copy_from)
            # Copy settings and vocabulary, never another person's history or model.
            for name in PROFILE_FILES:
                if (src / name).is_file():
                    shutil.copyfile(src / name, target / name)
            prof = read_json(target / "profile.json", {})
            prof["id"] = pid
            prof["display_name"] = display_name.strip()
            atomic_write_json(target / "profile.json", prof)
        else:
            atomic_write_json(target / "profile.json", blank_profile(pid, display_name.strip()))
            atomic_write_json(target / "personal.json",
                              {"version": 1, "dataset": "personal", "items": []})
            atomic_write_json(target / "saved_phrases.json",
                              {"version": 1, "dataset": "saved_phrases", "items": []})
        return pid
