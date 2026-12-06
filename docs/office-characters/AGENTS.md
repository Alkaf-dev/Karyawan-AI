# Instructions for coding agents

Before changing this project, read `README.md`, `docs/character-system.md`, and `characters.json`. The character registry is the single source of truth. Keep stable IDs and use each entry’s `asset` path as the public URL (`/` + `asset`). Do not rename, relocate, or fabricate image files. These are static PNG poses, not animated sprites. Keep visual assets separate from AI agent logic, prompts, permissions, and tool configuration. When adding a character, add its PNG under `public/assets/characters/<gender>/` and add a matching entry to `characters.json`.
