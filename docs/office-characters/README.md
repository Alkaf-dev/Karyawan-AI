# AI Virtual Office — Character Asset Library

40 faceless isometric chibi office-agent assets (20 male, 20 female), exported as transparent PNGs.

## Structure

```text
ai-virtual-office-character-library/
├── public/assets/
│   ├── characters/
│   │   ├── male/       # m-01 ... m-20
│   │   └── female/     # f-01 ... f-20
│   └── source/character-sheet.png
├── characters.json    # runtime manifest
├── docs/
│   └── character-system.md
└── README.md
```

## Use in a web app

Read `characters.json` and render the `asset` path. Keep the character `id` stable; use `role` and `gender` for filtering. Assets are served from `public/assets/` and are 3x upscaled from the generated 8×5 source sheet and retain alpha transparency.

```js
import manifest from './characters.json';

const manager = manifest.characters.find((character) => character.role === 'manager');
// In React: <img src={`/${manager.asset}`} alt={manager.alt} />
```

## OpenCode / CLI instructions

Ask the coding agent to treat `characters.json` as the single source of truth. Do not rename IDs or move files without updating the manifest. Do not generate paths from role names; use the `asset` field. For a new character, add a PNG under the correct gender folder and add a manifest entry matching the existing schema.
