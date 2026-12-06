"""Check the Character Asset Library wiring.

    python tools/office-characters/validate.py

Exits non-zero on any problem: every id listed once and well-formed, every reference PNG present
and transparent, every `ready` model present on disk (and no GLB left marked pending), every
animation slot configured, and every character given a 3D look for its procedural figure.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "frontend" / "public"
REGISTRY = ROOT / "frontend" / "src" / "data" / "office-characters.json"
LOOKS = ROOT / "frontend" / "src" / "lib" / "office-character-looks.ts"
SLOTS = {"idle", "walking", "working", "talking"}


def main() -> int:
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    entries = registry["characters"]
    looks = set(re.findall(r'^\s+"([mf]-\d{2})":', LOOKS.read_text(encoding="utf-8"), re.M))
    problems: list[str] = []
    ids = [entry["id"] for entry in entries]
    if len(ids) != len(set(ids)):
        problems.append("duplicate ids")
    if registry.get("count") != len(entries):
        problems.append(f"count says {registry.get('count')} but {len(entries)} characters are listed")
    ready = 0
    for entry in entries:
        cid = entry["id"]
        if not re.fullmatch(r"[mf]-\d{2}", cid):
            problems.append(f"{cid}: malformed id")
        if cid[0] != entry["gender"][0]:
            problems.append(f"{cid}: id does not match gender {entry['gender']}")
        reference = PUBLIC / entry["reference_image"]
        if not reference.exists():
            problems.append(f"{cid}: missing reference {entry['reference_image']}")
        else:
            image = Image.open(reference)
            if image.mode != "RGBA" or image.getextrema()[3][0] != 0:
                problems.append(f"{cid}: reference is not transparent")
        model = PUBLIC / entry["model"]["path"]
        status = entry["model"]["status"]
        if status == "ready":
            ready += 1
            if not model.exists() or model.read_bytes()[:4] != b"glTF":
                problems.append(f"{cid}: marked ready but {entry['model']['path']} is not a GLB")
        elif status == "pending_conversion":
            if model.exists():
                problems.append(f"{cid}: {entry['model']['path']} exists but is still marked pending_conversion")
        else:
            problems.append(f"{cid}: unknown model status {status}")
        if set(entry.get("animations", {})) != SLOTS:
            problems.append(f"{cid}: animation slots {sorted(entry.get('animations', {}))} != {sorted(SLOTS)}")
        if cid not in looks:
            problems.append(f"{cid}: no procedural look in office-character-looks.ts")
    for problem in problems:
        print("FAIL", problem)
    male = sum(e["gender"] == "male" for e in entries)
    print(f"{len(entries)} characters ({male} male, {len(entries) - male} female), {ready} GLB ready, "
          f"{len(entries) - ready} pending_conversion, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
