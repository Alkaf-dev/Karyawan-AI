"""Convert library characters to rigged, animated GLB models (Image-to-3D with Hunyuan3D).

    python tools/office-characters/convert_character.py f-01 [m-02 ...]

For each id in the registry (frontend/src/data/office-characters.json):
1. its reference PNG is padded onto a white square and sent to a local ComfyUI running the
   Hunyuan3D-2 image-to-shape nodes (checkpoint in models/checkpoints);
2. Blender colours the shape from the reference (front, plus a guessed back view), fits the
   CC0 Universal Animation Library skeleton to chibi proportions and exports the GLB with the
   idle / walking / working / talking clips the registry names;
3. the GLB goes to frontend/public/assets/characters/models/<gender>/<id>.glb and the registry
   entry flips from pending_conversion to ready. The office picks it up on the next load; any
   character still pending keeps its procedural figure.

Settings (environment): COMFYUI_URL (default http://127.0.0.1:8188), COMFYUI_DIR (ComfyUI folder,
for input/output files), HUNYUAN_CKPT, BLENDER (blender executable), UAL_GLB (the animation
library .glb). Reference PNGs are 2D art, never renamed into models: a model only exists once
this script has produced it.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PUBLIC = ROOT / "frontend" / "public"
REGISTRY = ROOT / "frontend" / "src" / "data" / "office-characters.json"

COMFYUI_URL = os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188")
COMFYUI_DIR = Path(os.environ.get("COMFYUI_DIR", Path.home() / "ComfyUI"))
HUNYUAN_CKPT = os.environ.get("HUNYUAN_CKPT", "hunyuan3d-dit-v2-mini.safetensors")
BLENDER = os.environ.get("BLENDER", str(Path.home() / "tools" / "blender-4.5.17-windows-x64" / "blender.exe"))
UAL_GLB = os.environ.get(
    "UAL_GLB", str(Path.home() / "tools" / "ual" / "extracted" / "Animation Library[Standard]" / "Godot" / "AnimationLibrary_Godot_Standard.glb")
)
WORK = ROOT / "tools" / "office-characters" / ".work"


def square_input(reference: Path, name: str) -> str:
    image = Image.open(reference).convert("RGBA")
    image = image.crop(image.getbbox())
    side = int(max(image.size) / 0.92)
    canvas = Image.new("RGBA", (side, side), (255, 255, 255, 255))
    canvas.alpha_composite(image, ((side - image.width) // 2, (side - image.height) // 2))
    file_name = f"{name}-square.png"
    canvas.convert("RGB").resize((1024, 1024), Image.LANCZOS).save(COMFYUI_DIR / "input" / file_name)
    return file_name


def hunyuan_shape(image_name: str, prefix: str) -> Path:
    workflow = {
        "1": {"class_type": "ImageOnlyCheckpointLoader", "inputs": {"ckpt_name": HUNYUAN_CKPT}},
        "2": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "3": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["1", 1], "image": ["2", 0], "crop": "none"}},
        "4": {"class_type": "Hunyuan3Dv2Conditioning", "inputs": {"clip_vision_output": ["3", 0]}},
        "5": {"class_type": "EmptyLatentHunyuan3Dv2", "inputs": {"resolution": 3072, "batch_size": 1}},
        "6": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 1.0}},
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["6", 0], "positive": ["4", 0], "negative": ["4", 1], "latent_image": ["5", 0],
                "seed": 12345, "steps": 30, "cfg": 5.0, "sampler_name": "euler", "scheduler": "normal", "denoise": 1.0,
            },
        },
        "8": {"class_type": "VAEDecodeHunyuan3D", "inputs": {"samples": ["7", 0], "vae": ["1", 2], "num_chunks": 8000, "octree_resolution": 256}},
        "9": {"class_type": "VoxelToMesh", "inputs": {"voxel": ["8", 0], "algorithm": "surface net", "threshold": 0.6}},
        "10": {"class_type": "SaveGLB", "inputs": {"mesh": ["9", 0], "filename_prefix": prefix}},
    }
    request = urllib.request.Request(
        f"{COMFYUI_URL}/prompt", data=json.dumps({"prompt": workflow}).encode(), headers={"Content-Type": "application/json"}
    )
    prompt_id = json.load(urllib.request.urlopen(request))["prompt_id"]
    while True:
        time.sleep(5)
        history = json.load(urllib.request.urlopen(f"{COMFYUI_URL}/history/{prompt_id}"))
        if prompt_id not in history:
            continue
        entry = history[prompt_id]
        if entry["status"].get("status_str") != "success":
            raise RuntimeError(f"Hunyuan3D failed: {entry['status']}")
        saved = entry["outputs"]["10"]["3d"][0]
        return COMFYUI_DIR / "output" / saved["subfolder"] / saved["filename"]


def convert(entry: dict) -> None:
    character_id = entry["id"]
    reference = PUBLIC / entry["reference_image"]
    WORK.mkdir(parents=True, exist_ok=True)
    print(f"[{character_id}] shape (Hunyuan3D)...", flush=True)
    shape = hunyuan_shape(square_input(reference, character_id), f"office-characters/{character_id}")
    back = WORK / f"{character_id}-back.png"
    subprocess.run([sys.executable, str(HERE / "back_view.py"), str(reference), str(back), "10"], check=True)
    target = PUBLIC / entry["model"]["path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"[{character_id}] rig + animations (Blender)...", flush=True)
    subprocess.run(
        [BLENDER, "-b", "--python-exit-code", "1", "-P", str(HERE / "rig_character_blender.py"), "--",
         str(shape), str(reference), str(back), UAL_GLB, str(target), "", "0.011"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    entry["model"]["status"] = "ready"
    print(f"[{character_id}] ready -> {target.relative_to(ROOT)}", flush=True)


def main(ids: list[str]) -> None:
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    by_id = {entry["id"]: entry for entry in registry["characters"]}
    unknown = [i for i in ids if i not in by_id]
    if unknown:
        sys.exit(f"unknown character id(s): {', '.join(unknown)}")
    for character_id in ids:
        convert(by_id[character_id])
        REGISTRY.write_text(json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
