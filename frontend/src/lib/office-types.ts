export type OfficeAppearance = {
  sprite_key: string;
  body_color: string;
  accent_color: string;
  hair_color: string;
  shirt_color: string;
  skin_tone: string;
  accessory: string;
  scale: number;
};

export type OfficePosition = {
  x: number;
  y: number;
  target_x: number | null;
  target_y: number | null;
  facing: string;
  is_moving: boolean;
  version: number;
};

export type OfficeEmployeeState = {
  state: string;
  previous_state: string;
  task_id: string | null;
  activity: string;
  progress: number | null;
  detail: string;
  updated_at: string;
};

export type OfficeTaskSummary = {
  id: string;
  title: string;
  task_type: string;
  status: string;
  priority: string;
  started_at: string | null;
  completed_at: string | null;
  error: string;
};

export type OfficePerformance = {
  tasks_completed: number;
  tasks_failed: number;
  avg_duration_ms: number;
  total_cost_usd: number;
  quality_score: number;
  business_impact_score: number;
};

export type OfficeEmployee = {
  id: string;
  agent_id: string;
  room_id: string | null;
  workstation_id: string | null;
  name: string;
  role_key: string;
  role_title: string;
  department_key: string;
  seniority: string;
  agent_status: string;
  employment_status: string;
  description: string;
  model: string;
  provider: string;
  capabilities: string[];
  appearance: OfficeAppearance | null;
  position: OfficePosition | null;
  state: OfficeEmployeeState | null;
  current_task: OfficeTaskSummary | null;
  performance: OfficePerformance;
};

export type OfficeRoom = {
  id: string;
  key: string;
  name: string;
  zone_type: string;
  department_key: string | null;
  description: string;
  icon: string;
  color: string;
  x: number;
  y: number;
  width: number;
  height: number;
  capacity: number;
  status: string;
  is_expandable: boolean;
  config: Record<string, unknown>;
  employee_count: number;
};

export type OfficeTile = {
  x: number;
  y: number;
  tile_type: string;
  room_id: string | null;
  color: string;
  is_walkable: boolean;
};

export type OfficeObject = {
  id: string;
  room_id: string | null;
  object_type: string;
  key: string;
  name: string;
  x: number;
  y: number;
  width: number;
  height: number;
  is_interactive: boolean;
  interaction_type: string;
  status: string;
  config: Record<string, unknown>;
};

export type OfficeWorkstation = {
  id: string;
  room_id: string;
  key: string;
  name: string;
  x: number;
  y: number;
  facing: string;
  object_type: string;
  status: string;
};

export type OfficeMeetingParticipant = {
  employee_id: string;
  role: string;
  attended: boolean;
};

export type OfficeMeeting = {
  id: string;
  room_id: string | null;
  task_id: string | null;
  title: string;
  agenda: string;
  status: string;
  scheduled_for: string | null;
  started_at: string | null;
  completed_at: string | null;
  summary: string;
  config: Record<string, unknown>;
  participants: OfficeMeetingParticipant[];
};

export type OfficeEvent = {
  sequence: number;
  event_id: string;
  event_type: string;
  schema_version: number;
  business_id: string;
  agent_id: string | null;
  task_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
};

/**
 * A library character the owner placed in a room. Visual only: a link to an employee lets it
 * show that agent's name and state, but never creates, activates or changes the agent.
 */
export type OfficePlacement = {
  id: string;
  room_id: string;
  character_id: string;
  label: string;
  role: string | null;
  x: number;
  y: number;
  posture: "standing" | "sitting";
  /** "auto" follows the linked employee's state (or stays idle when unlinked). */
  activity: string;
  employee_id: string | null;
  employee_name: string | null;
  agent_id: string | null;
  agent_status: string | null;
  employee_state: string | null;
};

export type OfficeSnapshot = {
  business_id: string;
  generated_at: string;
  sequence: number;
  building: {
    id: string;
    business_id: string;
    name: string;
    theme: string;
    width: number;
    height: number;
    status: string;
    config: Record<string, unknown>;
  };
  floor: {
    id: string;
    building_id: string;
    name: string;
    level: number;
    width: number;
    height: number;
    status: string;
    layout: Record<string, unknown>;
  };
  rooms: OfficeRoom[];
  tiles: OfficeTile[];
  objects: OfficeObject[];
  workstations: OfficeWorkstation[];
  employees: OfficeEmployee[];
  meetings: OfficeMeeting[];
  recent_events: OfficeEvent[];
  scenarios: {
    id: string;
    key: string;
    name: string;
    description: string;
    config: Record<string, unknown>;
    is_active: boolean;
  }[];
  placements?: OfficePlacement[];
  capabilities: Record<string, unknown>;
};

export type OfficeSocketStatus = "idle" | "connecting" | "live" | "reconnecting" | "offline";

export type OfficeCommandInput = {
  title: string;
  instruction: string;
  task_type: string;
  priority: "low" | "normal" | "high" | "urgent";
  execute: boolean;
  input?: Record<string, unknown>;
};
