# Character system contract for OpenCode

## Purpose
This library supplies visual agents for the AI Virtual Office interface. The assets are presentation-only; they do not define agent behavior, permissions, or AI capabilities.

## Data contract
`characters.json` is the canonical registry. Each item has:
- `id`: stable unique key (`m-01`…`m-20`, `f-01`…`f-20`).
- `gender`: `male` or `female`.
- `role`: one of `manager`, `developer`, `researcher`, `marketing`, `finance`, `assistant`, `hr`, `operations`, `designer`, `analyst`.
- `variant`: numeric variant within gender.
- `pose`: descriptive pose label; treat as metadata, not an animation.
- `asset`: project-relative PNG path.
- `format`, `transparent`, `sourceCell`, `alt`: rendering and provenance metadata.

## Required implementation rules
1. Load the manifest; never hard-code a separate character-to-file mapping.
2. Use `id` as the React key and persistent character identity.
3. Use `asset` directly as the image source.
4. Preserve aspect ratio with `object-fit: contain`; do not crop the character.
5. Provide `alt` text.
6. If a requested role has multiple matches, choose by stable `id` or explicit assignment; do not assume role is unique.
7. Do not interpret the PNG as a sprite animation. Each PNG is a single still pose.
8. Keep visual assets separate from agent configuration, prompts, tools, and permissions.

## Suggested React component
```jsx
export function OfficeCharacter({ character, className = '' }) {
  if (!character) return null;
  return (
    <img
      className={className}
      src={`/${character.asset}`}
      alt={character.alt}
      loading="lazy"
      draggable="false"
      style={{ width: '100%', height: '100%', objectFit: 'contain' }}
    />
  );
}
```

## Suggested CLI task prompt
```text
Integrate the AI Virtual Office Character Asset Library. Read README.md, docs/character-system.md, and characters.json first. Use characters.json as the single source of truth. Build a reusable OfficeCharacter component and a character selector filtered by gender and role. Preserve all IDs and asset paths. Do not invent missing assets or treat still PNGs as animations.
```
