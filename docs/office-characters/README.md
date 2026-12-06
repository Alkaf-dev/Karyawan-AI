# Character Asset Library (AI Business City)

The 40 library characters (`m-01`…`m-20`, `f-01`…`f-20`) are the residents of the virtual office.
The delivered library is the source of truth for every character's identity and look. Its README is
kept here as `SOURCE-README.md`, and the source folder itself is never modified.

## Where things live

| What | Path |
|---|---|
| Registry: id, name, gender, role, reference image, GLB path and status, animation clips | `frontend/src/data/office-characters.json` |
| Typed access: `getCharacter(id)`, categories, auto-pick, activity mapping, runtime view | `frontend/src/lib/office-characters.ts` |
| Reference PNGs (transparent, cleaned copies) | `frontend/public/assets/characters/references/{male,female}/` |
| Converted 3D models (GLB) | `frontend/public/assets/characters/models/{male,female}/<id>.glb` |
| Shared animation clips (reserved) | `frontend/public/assets/characters/animations/{idle,walking,working,talking}/` |
| Procedural stand-in looks, per id | `frontend/src/lib/office-character-looks.ts` |
| Picker UI and `<OfficeCharacter>` thumbnail | `frontend/src/components/office/office-character.tsx` |
| GLB loading and animation controller | `frontend/src/components/office/office-3d-skinned.ts` |

## Rules

- PNGs are 2D references, never models. A character's `model.status` stays `pending_conversion`
  until a real GLB exists. While a model is pending, missing or broken, the office draws the
  procedural chibi figure built from that character's look, and no error is raised.
- Ids never change. An employee's choice is stored as the id in `appearance.sprite_key`.
  `PATCH /businesses/{id}/office/employees/{id}/appearance` with `{"sprite_key": "f-01" | "auto"}`.
- The visual character is separate from the AI agent. Choosing or changing a character never
  changes what the agent can do.

## Tools (`tools/office-characters/`)

```bash
# import / refresh the library from the delivered folder (source is read only)
python tools/office-characters/import_references.py "<path>/ai-virtual-office-40-individual-characters"

# convert characters to rigged GLBs with Hunyuan3D (local ComfyUI) + Blender
python tools/office-characters/convert_character.py f-01 m-02

# check ids, paths, transparency, model status, animation slots and looks
python tools/office-characters/validate.py
```

`convert_character.py` needs ComfyUI with the Hunyuan3D-2 nodes and checkpoint, Blender 4.5 and
the CC0 Universal Animation Library (Quaternius). It reads its settings from environment variables
(`COMFYUI_URL`, `COMFYUI_DIR`, `HUNYUAN_CKPT`, `BLENDER`, `UAL_GLB`). Locally, Hunyuan3D-2mini
shapes come out rough. A bigger Hunyuan3D model or a hand-checked GLB gives better results, and
the office uses any GLB that carries the registry's clip names.
