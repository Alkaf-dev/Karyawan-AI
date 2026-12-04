# Character and Office Asset Guide

Date: 2026-12-03
Current status: procedural placeholder art, no final sprites installed
Renderer: PixiJS v8, isometric projection

## Current state

The office renders every employee procedurally from persisted appearance fields. There are
no image atlases, no character sheets and no downloaded third-party art in the repository.
This is intentional: the first release must not imply that final art exists.

Runtime flags in the office snapshot:

```json
{
  "sprite_mode": "procedural_placeholder",
  "final_art_assets": false
}
```

The UI displays: "Placeholder procedural art — final sprite assets not installed." Keep
those flags and the label until a real asset pack is integrated and verified.

Each employee has a persisted `employee_appearances` row:

- `sprite_key` (current default `procedural-employee`)
- `body_color`, `accent_color`, `hair_color`, `shirt_color`, `skin_tone`
- `accessory` (reserved)
- `scale` (`Numeric(4,2)`, currently 1.0)

The snapshot exposes these values so a future renderer can choose an atlas and palette
without inventing a different employee identity.

## Current visual contract

| Item | Value |
| --- | --- |
| Tile width | 44 px |
| Tile height | 22 px |
| Room size | 7 x 7 tiles (308 x 154 px footprint) |
| Employee origin | Feet at the tile position |
| Procedural body | Rounded torso from y=-17 to y=-2, width 10 px |
| Procedural head | Circle at y=-22, radius 5.2 px |
| Name label | Centered at y=-37 |
| Selection ring | Ellipse 13 x 6 px at the feet |
| Shadow | Ellipse 9 x 4 px at the feet |
| Status dot | Circle at (8, -28), radius 2.6 px |
| Depth sorting | `zIndex = x + y` |
| Movement speed | 3.2 tiles per second, client interpolation |

The character is drawn in a container whose anchor is the feet. A replacement sprite must
use the same feet anchor so pathfinding coordinates, depth sorting, shadows and labels stay
aligned.

## State colors

The current status dot and future animation variants use these states:

| State | Color | Typical cause |
| --- | --- | --- |
| `IDLE` | `#94a3b8` | No active task |
| `THINKING` | `#fbbf24` | Task created/queued or approval resolved |
| `WORKING` | `#5eead4` | Generic execution |
| `RESEARCHING` | `#60a5fa` | Research task types |
| `WRITING` | `#a78bfa` | Script/copy/SEO work |
| `DESIGNING` | `#f472b6` | Thumbnail/brand/image design |
| `RECORDING` | `#fb923c` | Video production/TTS |
| `EDITING` | `#38bdf8` | Video/subtitle editing |
| `COLLABORATING` | `#2dd4bf` | Operations/cross-team work |
| `VIDEO_EDITING` | `#fb923c` | Legacy alias kept in the renderer |
| `POSTING` | `#34d399` | Publishing |
| `REVIEWING` | `#facc15` | QA/review |
| `DEVELOPING` | `#22d3ee` | Reserved technical work |
| `IN_MEETING` | `#c084fc` | Real meeting in progress |
| `WAITING_APPROVAL` | `#f59e0b` | Approval request pending |
| `ERROR` | `#fb7185` | Task or publishing failure |
| `PAUSED` | `#64748b` | Owner paused the agent |

Color is never the only signal: the employee inspector shows the state name, activity,
task and progress, and the roster shows text status.

## Requested final asset contract

These are the requirements for an artist or asset pipeline. The loader described here does
not exist yet; this section is the contract to implement against.

### Employee atlas

- Base cell: 32 x 48 px at 1x, feet anchored at the bottom center.
- Output at 1x and 2x (64 x 96 px) for high-DPI screens.
- Transparent PNG or lossless WebP atlas; no baked background, no baked drop shadow.
- Consistent top-left light source; soft outline matching the existing dark UI.
- Keep the silhouette readable at a 44 x 22 px tile footprint.
- Face directions: south, east, north, west. If only one direction is supplied, use south
  and mirror horizontally for east/west; north can reuse south until real art exists.
- Suggested animations and frames:
  - `idle`: 2-4 frames, 4-6 fps
  - `walk`: 4-6 frames per direction, 8 fps
  - `working`: 2-3 frames, looped slowly
  - `meeting`: 2 frames
  - `approval`: 1-2 frames (waiting pose)
  - `error`: 1 frame (distress pose)
  - `paused`: 1 frame (relaxed pose)
- Frame timing is a renderer concern; the manifest should declare frames and durations.
- Do not bake employee names, task text or numbers into sprites.

### Palette and variants

- Keep the persisted color roles: shirt/body, accent, hair, skin.
- Provide a neutral base that can be tinted, or supply enough variants for the current
  deterministic palette generation.
- Do not encode role or department only through color; use badges, labels and room context.
- Accessories are optional and must not obscure the face or status dot.

### Furniture and rooms

Current rooms and furniture are drawn as isometric boxes with palette-driven colors. Final
tiles/objects should provide:

- Diamond floor tiles with a 44 x 22 px top face and correct edge alignment.
- Door tiles that read as glass/teal and remain visually walkable.
- Furniture with a defined footprint in tile units (`width` x `height`) and a height in
  pixels. The renderer currently derives box faces from those values.
- A consistent pivot at the object's floor center.
- No perspective that conflicts with the 2:1 isometric grid.

Suggested minimum set: desk, chair, meeting table, couch, plant, server rack, whiteboard,
coffee machine, bookshelf, TV, studio light, camera, storage, counter, reception desk.

### File and manifest conventions

Proposed layout:

```text
frontend/public/office/
  employees/
    base.manifest.json
    base@1x.png
    base@2x.png
  tiles/
    floor.manifest.json
    floor@1x.png
    floor@2x.png
  objects/
    object.manifest.json
    object@1x.png
    object@2x.png
```

Each manifest should declare:

```json
{
  "sprite_key": "employee-base-v1",
  "image": "base@1x.png",
  "image_2x": "base@2x.png",
  "cell": { "width": 32, "height": 48 },
  "anchor": { "x": 0.5, "y": 1.0 },
  "directions": ["south", "east", "north", "west"],
  "animations": {
    "idle": { "frames": [0, 1], "fps": 4, "loop": true },
    "walk": { "frames": [2, 3, 4, 5], "fps": 8, "loop": true }
  }
}
```

Use stable lowercase keys and version suffixes. Never overwrite an existing key with
different geometry; publish a new version.

## Integration plan

1. Add a client-side asset manifest loader with a hard fallback to the procedural renderer.
2. Map `employee_appearances.sprite_key` to a manifest. Unknown keys use the fallback.
3. On load failure, keep the procedural employee and log a non-fatal warning. Never render
   an empty employee or fake a different character.
4. Replace the `body`/`head`/status-dot graphics with an `AnimatedSprite` while keeping the
   container anchor, selection ring, shadow, name label and depth sorting.
5. Drive animations from the existing state: `IDLE`, `WORKING`/task-specific states,
   `IN_MEETING`, `WAITING_APPROVAL`, `ERROR`, `PAUSED`.
6. Keep the persisted coordinates authoritative. Playback must not move the authoritative
   position ahead of the server.
7. Set `sprite_mode` and `final_art_assets` in `office/capabilities` only after the loader
   and assets are installed and verified. Remove the placeholder notice at that point.
8. Add a visual regression check or screenshot test for the default floor at desktop and
   mobile sizes.

## QA checklist

- Transparent edges, no white halo, no cropped feet or hair.
- Feet anchor aligns with the tile center at every zoom level and camera position.
- Character remains readable over all room floor colors and corridors.
- Walk animation loops without foot sliding relative to the 3.2 tiles/second movement.
- Depth order is correct when employees cross in front of/behind furniture.
- Selection ring, shadow and label do not detach during movement.
- State dot/status is visible and matches the inspector for every state.
- 1x and 2x assets render without blur or aliasing at common device pixel ratios.
- Assets load with a cache-busting hash or versioned path.
- Every asset has a license compatible with commercial use and an attribution record if
  required.

## Do not

- Do not add generated or downloaded sprites and claim they are final without review.
- Do not bake room labels, employee names, task titles or currency values into images.
- Do not use color alone to communicate state.
- Do not change the tile grid, feet anchor or coordinate units without updating pathfinding,
  snapshots and the database seed together.
