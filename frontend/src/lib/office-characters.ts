// Character Asset Library for the virtual office: a typed view over `src/data/office-characters.json`
// (the canonical registry, see docs/office-characters/). Presentation only: which character an
// employee wears never affects what the AI agent behind it can do.
import manifest from "@/data/office-characters.json";
import type { OfficeEmployee } from "@/lib/office-types";

export type CharacterGender = "male" | "female";
export type CharacterRole =
  | "manager"
  | "developer"
  | "researcher"
  | "marketing"
  | "finance"
  | "assistant"
  | "hr"
  | "operations"
  | "designer"
  | "analyst";

export type OfficeCharacterEntry = {
  id: string;
  gender: CharacterGender;
  role: CharacterRole;
  variant: number;
  pose: string;
  /** Path relative to `public/`; served at `/${asset}`. */
  asset: string;
  format: string;
  transparent: boolean;
  sourceCell: { row: number; column: number };
  alt: string;
};

export const CHARACTERS: readonly OfficeCharacterEntry[] = manifest.characters as OfficeCharacterEntry[];

export const CHARACTER_GENDERS: readonly CharacterGender[] = ["male", "female"];
export const CHARACTER_ROLES: readonly CharacterRole[] = [
  "manager",
  "developer",
  "researcher",
  "marketing",
  "finance",
  "assistant",
  "hr",
  "operations",
  "designer",
  "analyst",
];

export const GENDER_LABELS: Record<CharacterGender, string> = { male: "Pria", female: "Wanita" };
export const ROLE_LABELS: Record<CharacterRole, string> = {
  manager: "Manager",
  developer: "Developer",
  researcher: "Researcher",
  marketing: "Marketing",
  finance: "Finance",
  assistant: "Assistant",
  hr: "HR",
  operations: "Operations",
  designer: "Designer",
  analyst: "Analyst",
};

const byId = new Map(CHARACTERS.map((character) => [character.id, character]));

export function getCharacter(id: string | null | undefined) {
  return id ? (byId.get(id) ?? null) : null;
}

/** Public URL of a character's PNG, straight from its manifest `asset` field. */
export function characterSrc(character: OfficeCharacterEntry) {
  return `/${character.asset}`;
}

/** Characters matching the filters, in stable id order. Roles are not unique: expect several. */
export function filterCharacters(filters: { gender?: CharacterGender | null; role?: CharacterRole | null } = {}) {
  return CHARACTERS.filter(
    (character) => (!filters.gender || character.gender === filters.gender) && (!filters.role || character.role === filters.role),
  )
    .slice()
    .sort((a, b) => a.id.localeCompare(b.id));
}

// ---------------------------------------------------------------- automatic assignment

function hash(value: string) {
  let result = 2166136261;
  for (let i = 0; i < value.length; i += 1) {
    result ^= value.charCodeAt(i);
    result = Math.imul(result, 16777619);
  }
  return Math.abs(result);
}

/**
 * Visual role for an office employee. This maps job titles to the library's ten looks only;
 * it is not a permission or capability mapping.
 */
export function characterRoleFor(employee: Pick<OfficeEmployee, "role_key" | "department_key">): CharacterRole {
  const key = employee.role_key.toLowerCase();
  const department = employee.department_key.toLowerCase();
  if (key === "ceo" || key === "coo" || key.endsWith("_director")) return "manager";
  if (department === "social_media") return "marketing";
  if (key.includes("designer") || key.startsWith("video_") || key.includes("voiceover") || key.includes("subtitle")) return "designer";
  if (key.includes("analyst") || key.includes("optimizer")) return "analyst";
  if (key.includes("researcher") || key.includes("fact_checker")) return "researcher";
  if (department === "finance" || key.includes("budget") || key.includes("financial")) return "finance";
  if (key.includes("qa") || key.includes("seo") || key.includes("developer") || key.includes("engineer")) return "developer";
  if (key.includes("reviewer") || key.includes("operations")) return "operations";
  if (key.includes("strategist") || key.includes("brand") || key.includes("marketing")) return "marketing";
  if (key.includes("recruit") || key.includes("people") || key.includes("hr")) return "hr";
  if (key.includes("manager")) return "manager";
  return "assistant";
}

/** Deterministic pick for an employee without an explicit choice: same employee, same look. */
export function autoCharacterFor(employee: Pick<OfficeEmployee, "id" | "role_key" | "department_key">) {
  const seed = hash(employee.id);
  const gender: CharacterGender = seed % 2 === 0 ? "male" : "female";
  const role = characterRoleFor(employee);
  const pool = filterCharacters({ gender, role });
  const fallback = pool.length > 0 ? pool : filterCharacters({ gender });
  return fallback[(seed >> 3) % fallback.length];
}

/** The character an employee wears: their explicit choice (`appearance.sprite_key`) or the automatic one. */
export function characterFor(employee: Pick<OfficeEmployee, "id" | "role_key" | "department_key" | "appearance">) {
  return getCharacter(employee.appearance?.sprite_key) ?? autoCharacterFor(employee);
}

/** True when the employee has an explicit choice rather than the automatic one. */
export function hasChosenCharacter(employee: Pick<OfficeEmployee, "appearance">) {
  return Boolean(getCharacter(employee.appearance?.sprite_key));
}
