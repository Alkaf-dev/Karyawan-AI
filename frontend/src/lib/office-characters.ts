// Character Asset Library for the virtual office: a typed registry over
// `src/data/office-characters.json` (written by tools/office-characters/import_references.py).
// Presentation only: which character an employee wears never changes what the AI agent behind
// it can do, and placing a character never creates or activates an agent.
import registry from "@/data/office-characters.json";
import type { OfficeEmployee } from "@/lib/office-types";

export type CharacterGender = "male" | "female";
export type CharacterRole =
  | "manager"
  | "executive"
  | "team-lead"
  | "developer"
  | "analyst"
  | "researcher"
  | "finance"
  | "assistant"
  | "support"
  | "operations";

export type ModelStatus = "ready" | "pending_conversion";
export type AnimationSlot = "idle" | "walking" | "working" | "talking";

export type OfficeCharacterEntry = {
  id: string;
  name: string;
  gender: CharacterGender;
  role: CharacterRole;
  /** Transparent reference PNG, relative to `public/`. */
  reference_image: string;
  /** Path of the original image inside the delivered library folder. */
  source_image: string;
  size: [number, number];
  model: { path: string; status: ModelStatus };
  animations: Record<AnimationSlot, { clip: string; folder: string }>;
};

/** Drag-and-drop payload type for a library character dragged from the Character Library panel. */
export const CHARACTER_DRAG_TYPE = "application/x-office-character";

export const CHARACTERS: readonly OfficeCharacterEntry[] = registry.characters as OfficeCharacterEntry[];

export const CHARACTER_GENDERS: readonly CharacterGender[] = ["male", "female"];
export const GENDER_LABELS: Record<CharacterGender, string> = { male: "Male", female: "Female" };
export const ROLE_LABELS: Record<CharacterRole, string> = {
  manager: "Manager",
  executive: "Executive",
  "team-lead": "Team Lead",
  developer: "Developer",
  analyst: "Analyst",
  researcher: "Researcher",
  finance: "Finance",
  assistant: "Assistant",
  support: "Support",
  operations: "Operations",
};

/**
 * Library panel categories: the characters of some roles, plus any picked by id. A category can
 * borrow characters from other roles (the library has no marketing role, so Marketing lists the
 * smart-casual, creative-looking ones); a character may sit in more than one category.
 */
export type CharacterCategory = { key: string; label: string; roles: readonly CharacterRole[]; ids?: readonly string[] };
export const CHARACTER_CATEGORIES: readonly CharacterCategory[] = [
  { key: "managers", label: "Managers", roles: ["manager", "executive", "team-lead"] },
  { key: "developers", label: "Developers", roles: ["developer"] },
  { key: "researchers", label: "Researchers", roles: ["researcher", "analyst"] },
  { key: "marketing", label: "Marketing", roles: [], ids: ["m-08", "m-13", "m-15", "m-17", "f-07", "f-16", "f-19", "f-20"] },
  { key: "finance", label: "Finance", roles: ["finance"] },
  { key: "assistants", label: "Assistants", roles: ["assistant", "support"] },
  { key: "operations", label: "Operations", roles: ["operations"] },
];

/** True when the character is listed in the category. */
export function inCategory(category: CharacterCategory, character: Pick<OfficeCharacterEntry, "id" | "role">) {
  return category.roles.includes(character.role) || Boolean(category.ids?.includes(character.id));
}

const byId = new Map(CHARACTERS.map((character) => [character.id, character]));

/** A character by its library id (`m-01`, `f-01`, ...), or null for an unknown id. */
export function getCharacter(id: string | null | undefined) {
  return id ? (byId.get(id) ?? null) : null;
}

/** Public URL of the character's reference PNG. */
export function characterReferenceSrc(character: OfficeCharacterEntry) {
  return `/${character.reference_image}`;
}

/** Public URL of the character's GLB, or null while it is pending conversion. */
export function characterModelUrl(character: OfficeCharacterEntry) {
  return character.model.status === "ready" ? `/${character.model.path}` : null;
}

export function filterCharacters(filters: { gender?: CharacterGender | null; category?: string | null; role?: CharacterRole | null } = {}) {
  const category = filters.category ? CHARACTER_CATEGORIES.find((item) => item.key === filters.category) : null;
  return CHARACTERS.filter(
    (character) =>
      (!filters.gender || character.gender === filters.gender) &&
      (!filters.role || character.role === filters.role) &&
      (!category || inCategory(category, character)),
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
 * Library role that best fits an office employee's job. Visual only: it picks a look, not a
 * permission or capability.
 */
export function characterRoleFor(employee: Pick<OfficeEmployee, "role_key" | "department_key">): CharacterRole {
  const key = employee.role_key.toLowerCase();
  const department = employee.department_key.toLowerCase();
  if (key === "ceo" || key === "coo" || key.endsWith("_director")) return "executive";
  if (key.includes("lead") || key.includes("head")) return "team-lead";
  if (key.includes("manager")) return "manager";
  if (department === "finance" || key.includes("budget") || key.includes("financial") || key.includes("expense")) return "finance";
  if (key.includes("researcher") || key.includes("fact_checker")) return "researcher";
  if (key.includes("analyst") || key.includes("optimizer") || key.includes("seo")) return "analyst";
  if (key.includes("developer") || key.includes("engineer") || key.includes("designer") || key.startsWith("video_") || key.includes("editor")) return "developer";
  if (key.includes("qa") || key.includes("reviewer") || key.includes("operations")) return "operations";
  if (department === "social_media" || key.includes("support") || key.includes("community")) return "support";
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

// ---------------------------------------------------------------- activities

export type CharacterActivity =
  | "idle"
  | "sitting"
  | "working"
  | "typing"
  | "walking"
  | "talking"
  | "presenting"
  | "reading"
  | "meeting";

export const ACTIVITY_LABELS: Record<CharacterActivity, string> = {
  idle: "Santai",
  sitting: "Duduk",
  working: "Bekerja",
  typing: "Mengetik",
  walking: "Berjalan",
  talking: "Berbicara",
  presenting: "Presentasi",
  reading: "Membaca",
  meeting: "Rapat",
};

const TYPING_STATES = new Set(["WRITING", "DEVELOPING", "POSTING", "EDITING", "VIDEO_EDITING"]);
const READING_STATES = new Set(["RESEARCHING", "REVIEWING", "WAITING_APPROVAL"]);

/** Activity shown for an employee's live work state and where their figure is. */
export function activityForState(state: string | null | undefined, place: { seated: boolean; moving: boolean }): CharacterActivity {
  if (place.moving) return "walking";
  const value = (state ?? "IDLE").toUpperCase();
  if (value === "IN_MEETING") return "meeting";
  if (value === "COLLABORATING") return "talking";
  // at the CEO's desk handing in the report
  if (value === "REPORTING") return "talking";
  // no state is called presenting yet: recording (in the studio) is the closest, standing up
  if (value === "PRESENTING" || value === "RECORDING") return place.seated ? "talking" : "presenting";
  if (TYPING_STATES.has(value)) return place.seated ? "typing" : "working";
  if (READING_STATES.has(value)) return "reading";
  if (value === "IDLE" || value === "PAUSED") return place.seated ? "sitting" : "idle";
  return place.seated ? "working" : "idle";
}

// ---------------------------------------------------------------- runtime view

/** A library character as it lives in the office: identity from the registry, state from the office. */
export type CharacterInstance = {
  character: OfficeCharacterEntry;
  modelUrl: string | null;
  agentId: string | null;
  employeeId: string | null;
  roomId: string | null;
  workstationId: string | null;
  activity: CharacterActivity;
  /** "working" while the agent is active, "paused" when paused, "unassigned" for a placed character without an agent. */
  availability: "working" | "paused" | "unassigned";
};

export function characterInstanceFor(employee: OfficeEmployee, place: { seated: boolean; moving: boolean } = { seated: false, moving: false }): CharacterInstance {
  const character = characterFor(employee);
  return {
    character,
    modelUrl: characterModelUrl(character),
    agentId: employee.agent_id ?? null,
    employeeId: employee.id,
    roomId: employee.room_id ?? null,
    workstationId: employee.workstation_id ?? null,
    activity: activityForState(employee.state?.state, place),
    availability: !employee.agent_id ? "unassigned" : employee.agent_status === "paused" ? "paused" : "working",
  };
}
