"""Import the Character Asset Library into the app.

    python tools/office-characters/import_references.py <source-folder>

<source-folder> is the library as delivered (male/, female/, characters.json). The source is only
read, never changed. For every character this writes a cleaned copy to
frontend/public/assets/characters/references/<gender>/<same file name>:

- the near-white sheet background becomes transparent (soft edge, ground shadow dropped);
- slivers of neighbouring characters and sheet captions cut in by the crop are removed, keeping
  only the character itself (the largest connected shape).

It then (re)writes the registry frontend/src/data/office-characters.json, keeping each id and
file name, and marking every 3D model `pending_conversion` until a GLB exists under
frontend/public/assets/characters/models/<gender>/<id>.glb.
"""
from __future__ import annotations

import json
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "frontend" / "public"
REFERENCES = PUBLIC / "assets" / "characters" / "references"
MODELS = PUBLIC / "assets" / "characters" / "models"
REGISTRY = ROOT / "frontend" / "src" / "data" / "office-characters.json"

# distance from the sheet background colour: below LOW is background, above HIGH is character
LOW, HIGH = 14.0, 40.0
# pale pixels within this distance of the backdrop may be flooded as background (the shadow is ~40)
FLOOD = 60.0

ROLE_NAMES = {
    "manager": "Manager",
    "executive": "Executive",
    "developer": "Developer",
    "analyst": "Analyst",
    "assistant": "Assistant",
    "finance": "Finance",
    "team-lead": "Team Lead",
    "researcher": "Researcher",
    "operations": "Operations",
    "support": "Support",
}

ANIMATIONS = {
    # clip names a rigged GLB is expected to carry; office falls back to procedural poses
    "idle": {"clip": "Idle_Loop", "folder": "animations/idle"},
    "walking": {"clip": "Walk_Loop", "folder": "animations/walking"},
    "working": {"clip": "Sitting_Idle_Loop", "folder": "animations/working"},
    "talking": {"clip": "Idle_Talking_Loop", "folder": "animations/talking"},
}


def background_colour(rgb: np.ndarray) -> np.ndarray:
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bright = border[border.mean(axis=1) > 230]
    return np.median(bright if len(bright) else border, axis=0)


def largest_component(mask: np.ndarray) -> np.ndarray:
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    best, best_size, current = 0, 0, 0
    for y in range(h):
        for x in range(w):
            if not mask[y, x] or labels[y, x]:
                continue
            current += 1
            size = 0
            queue = deque([(y, x)])
            labels[y, x] = current
            while queue:
                cy, cx = queue.popleft()
                size += 1
                for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not labels[ny, nx]:
                        labels[ny, nx] = current
                        queue.append((ny, nx))
            if size > best_size:
                best, best_size = current, size
    return labels == best


def flood_from_border(passable: np.ndarray) -> np.ndarray:
    """Pixels reachable from the image border through `passable` pixels."""
    h, w = passable.shape
    seen = np.zeros((h, w), dtype=bool)
    queue = deque()
    for y in range(h):
        for x in (0, w - 1):
            if passable[y, x] and not seen[y, x]:
                seen[y, x] = True
                queue.append((y, x))
    for x in range(w):
        for y in (0, h - 1):
            if passable[y, x] and not seen[y, x]:
                seen[y, x] = True
                queue.append((y, x))
    while queue:
        cy, cx = queue.popleft()
        for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
            if 0 <= ny < h and 0 <= nx < w and passable[ny, nx] and not seen[ny, nx]:
                seen[ny, nx] = True
                queue.append((ny, nx))
    return seen


def clean(path: Path) -> Image.Image:
    rgb = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
    bg = background_colour(rgb)
    distance = np.linalg.norm(rgb - bg, axis=2)
    saturation = rgb.max(axis=2) - rgb.min(axis=2)
    # background is whatever pale, unsaturated colour connects to the border: this takes the soft
    # ground shadow too, but not a white shirt, which sits inside the character's outline
    passable = (distance < FLOOD) & (saturation < 28) & (rgb.mean(axis=2) > 185)
    background = flood_from_border(passable)
    # the character is the biggest solid shape; neighbours' slivers and captions are smaller
    body = largest_component(~background)
    alpha = body.astype(np.float32)
    # soft 1 px edge: background pixels touching the body fade by their distance from the backdrop
    ring = np.zeros_like(body)
    ring[1:] |= body[:-1]
    ring[:-1] |= body[1:]
    ring[:, 1:] |= body[:, :-1]
    ring[:, :-1] |= body[:, 1:]
    ring &= ~body
    alpha[ring] = np.clip((distance[ring] - LOW) / (HIGH - LOW), 0, 1)
    rgba = np.dstack([rgb, alpha * 255]).astype(np.uint8)
    image = Image.fromarray(rgba, "RGBA")
    return image.crop(image.getbbox())


def main(source: Path) -> None:
    manifest = json.loads((source / "characters.json").read_text(encoding="utf-8"))
    entries = []
    for item in manifest["characters"]:
        character_id = item["id"]
        gender = item["gender"]
        role = item["role_label"]
        reference = Path(item["reference_image"])
        target = REFERENCES / gender / reference.name
        target.parent.mkdir(parents=True, exist_ok=True)
        image = clean(source / reference)
        image.save(target, optimize=True)
        model = MODELS / gender / f"{character_id}.glb"
        number = int(character_id.split("-")[1])
        entries.append(
            {
                "id": character_id,
                "name": f"{ROLE_NAMES.get(role, role.title())} {number:02d}",
                "gender": gender,
                "role": role,
                "reference_image": f"assets/characters/references/{gender}/{reference.name}",
                "source_image": item["reference_image"],
                "size": list(image.size),
                "model": {
                    "path": f"assets/characters/models/{gender}/{character_id}.glb",
                    "status": "ready" if model.exists() else "pending_conversion",
                },
                "animations": ANIMATIONS,
            }
        )
        print(f"{character_id}  {image.size[0]}x{image.size[1]}  -> {target.relative_to(ROOT)}")
    registry = {
        "library": manifest.get("library", "AI Virtual Office"),
        "version": 2,
        "count": len(entries),
        "note": "Reference PNGs are 2D art; 3D models are GLB files converted separately (see tools/office-characters).",
        "characters": entries,
    }
    REGISTRY.write_text(json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"registry: {len(entries)} characters -> {REGISTRY.relative_to(ROOT)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
