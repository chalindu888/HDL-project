"""Settings validation and conversion to SET_SCAN / SET_PRESS frames."""

from __future__ import annotations

import copy
from typing import Any

from . import protocol as P


class SettingsError(ValueError):
    pass


def scan_frames(settings: dict) -> tuple[P.SetScan, P.SetDwell, P.SetPress]:
    """Convert ``settings.scanning`` (ms) into v3 protocol frames and range-check.

    Values are rounded DOWN to the protocol unit (100 ms or 10 ms), so a
    timing is never made longer than requested (e.g. 2250 ms -> 22).
    ``auto_advance: false`` sends a scan period of 0 (cursor moves only on
    the board buttons); the stored scan_period_ms is still validated so it
    can be switched back on.
    """
    s = settings.get("scanning", {})

    def units(key: str, unit: int) -> int:
        v = s.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise SettingsError(f"scanning.{key} must be a number")
        return int(v // unit)

    period = units("scan_period_ms", 100)
    dwell = units("first_item_dwell_ms", 100)
    loops = s.get("max_loops")
    if isinstance(loops, bool) or not isinstance(loops, int):
        raise SettingsError("scanning.max_loops must be an integer")
    auto = s.get("auto_advance", True)
    if not isinstance(auto, bool):
        raise SettingsError("scanning.auto_advance must be true or false")
    accept = units("accept_ms", 10)
    long_ = units("long_press_ms", 100)
    very = units("very_long_press_ms", 100)
    checks = [
        (5 <= period <= 300, "scan_period_ms must be 500-30000 ms"),
        (5 <= dwell <= 450, "first_item_dwell_ms must be 500-45000 ms"),
        (1 <= loops <= 9, "max_loops must be 1-9"),
        (1 <= accept <= 50, "accept_ms must be 10-500 ms"),
        (3 <= long_ <= 30, "long_press_ms must be 300-3000 ms"),
        (long_ + 5 <= very <= 100,
         "very_long_press_ms must be at least long_press_ms + 500 ms and at most 10000 ms"),
    ]
    for ok, msg in checks:
        if not ok:
            raise SettingsError(msg)
    return (P.SetScan(period if auto else 0, loops), P.SetDwell(dwell),
            P.SetPress(accept, long_, very))


def _same_kind(old: Any, new: Any) -> bool:
    if isinstance(old, bool) or isinstance(new, bool):
        return isinstance(old, bool) and isinstance(new, bool)
    if isinstance(old, (int, float)):
        return isinstance(new, (int, float))
    if old is None or isinstance(old, str):
        return new is None or isinstance(new, str)
    return False


def merge(current: dict, patch: Any, path: str = "settings") -> dict:
    """Deep-merge ``patch`` into a copy of ``current``.

    Only existing keys may be set, and each value must keep its JSON kind
    (bool / number / string-or-null / object). Raises SettingsError.
    """
    if not isinstance(patch, dict):
        raise SettingsError(f"{path} patch must be an object")
    out = copy.deepcopy(current)
    for k, v in patch.items():
        if k not in out:
            raise SettingsError(f"unknown setting {path}.{k}")
        if isinstance(out[k], dict):
            out[k] = merge(out[k], v, f"{path}.{k}")
        elif _same_kind(out[k], v):
            out[k] = v
        else:
            raise SettingsError(f"wrong type for {path}.{k}")
    return out


def validate(settings: dict) -> None:
    scan_frames(settings)
    v = settings.get("voice", {})
    if not 50 <= v.get("rate", 160) <= 400:
        raise SettingsError("voice.rate must be 50-400")
    if not 0.0 <= v.get("volume", 1.0) <= 1.0:
        raise SettingsError("voice.volume must be 0.0-1.0")
