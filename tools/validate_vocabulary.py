"""Validate the shared vocabulary datasets and a profile.

Usage:  python tools/validate_vocabulary.py [profile_dir]
Exit code 0 when everything is consistent, 1 otherwise.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORD_TYPES = {"pronoun", "verb", "noun", "adjective", "adverb", "connector", "negation",
              "question", "time", "interjection", "name"}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(profile_dir):
    errors = []
    voc = ROOT / "shared" / "vocabulary"
    cats = load(voc / "categories.json")
    words = load(voc / "core.json")["items"] + load(voc / "extended.json")["items"]
    phrases = load(voc / "phrases.json")["items"]
    personal = load(profile_dir / "personal.json")["items"]
    saved = load(profile_dir / "saved_phrases.json")["items"]
    profile = load(profile_dir / "profile.json")

    cat_ids = {c["id"] for c in cats["phrase_categories"]} | {"cat.saved"}
    wg_ids = {g["id"] for g in cats["word_groups"]}
    custom = {c["id"] for c in profile.get("custom_categories", [])}

    seen = set()
    for item in words + personal + phrases + saved:
        if item["id"] in seen:
            errors.append("duplicate id " + item["id"])
        seen.add(item["id"])
    word_ids = {w["id"] for w in words + personal}

    for w in words + personal:
        if w["category"] not in wg_ids | custom:
            errors.append("%s: unknown word group %s" % (w["id"], w["category"]))
        if w["type"] not in WORD_TYPES:
            errors.append("%s: bad type %s" % (w["id"], w["type"]))
        if not re.match(r"^[wu]\.[a-z0-9_]+$", w["id"]):
            errors.append("%s: bad word id" % w["id"])
    for p in phrases + saved:
        if p["category"] not in cat_ids | custom:
            errors.append("%s: unknown category %s" % (p["id"], p["category"]))
        for t in p.get("tokens") or []:
            if t not in word_ids:
                errors.append("%s: unknown token %s" % (p["id"], t))

    # Legacy mapping must cover the FPGA message ROM exactly
    legacy = {p["legacy_id"]: p for p in phrases if p.get("legacy_id") is not None}
    if sorted(legacy) != list(range(24)):
        errors.append("legacy_id must cover 0..23 exactly")
    cat_v1 = load(ROOT / "shared" / "catalogue" / "messages.json")["messages"]
    rom = dict(re.findall(r"5'd(\d+):\s+msg_text = \"([^\"]*)\"",
                          (ROOT / "rtl" / "message_mem.v").read_text()))
    for m in cat_v1:
        if rom.get(str(m["id"]), "").rstrip() != m["fpga_text"]:
            errors.append("messages.json id %d does not match message_mem.v" % m["id"])

    for oid in profile.get("category_order", []) + profile.get("word_group_order", []):
        if oid not in cat_ids | wg_ids | custom:
            errors.append("profile order references unknown id " + oid)

    print("words=%d personal=%d phrases=%d saved=%d categories=%d word_groups=%d"
          % (len(words), len(personal), len(phrases), len(saved), len(cat_ids) - 1, len(wg_ids)))
    for e in errors:
        print("ERROR:", e)
    print("VOCABULARY OK" if not errors else "VOCABULARY INVALID (%d errors)" % len(errors))
    return 1 if errors else 0


if __name__ == "__main__":
    prof = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "shared" / "profiles" / "sample"
    sys.exit(main(prof))
