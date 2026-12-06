"use client";

import { create } from "zustand";

import type {
  OfficeEmployee,
  OfficeEvent,
  OfficePosition,
  OfficeSnapshot,
  OfficeSocketStatus,
} from "@/lib/office-types";

const TASK_STATE: Record<string, string> = {
  market_research: "RESEARCHING",
  research: "RESEARCHING",
  trend_research: "RESEARCHING",
  competitor_analysis: "RESEARCHING",
  audience_research: "RESEARCHING",
  opportunity_analysis: "THINKING",
  strategy: "THINKING",
  business_plan: "THINKING",
  growth_strategy: "THINKING",
  brand_identity: "DESIGNING",
  content_plan: "THINKING",
  ideation: "THINKING",
  calendar_planning: "THINKING",
  script: "WRITING",
  copy: "WRITING",
  seo: "WRITING",
  storytelling: "WRITING",
  fact_check: "RESEARCHING",
  thumbnail: "DESIGNING",
  image_generation: "DESIGNING",
  video_production: "RECORDING",
  video_editing: "EDITING",
  tts: "RECORDING",
  subtitles: "EDITING",
  quality_review: "THINKING",
  qa: "THINKING",
  compliance: "THINKING",
  platform_policy: "THINKING",
  technical_qa: "THINKING",
  meeting: "IN_MEETING",
  executive_report: "THINKING",
  operations: "COLLABORATING",
  analytics_review: "THINKING",
  content_calendar: "THINKING",
  content_ideas: "THINKING",
  content_repurpose: "WRITING",
  publishing: "WORKING",
};

const TERMINAL = new Set([
  "agent.task.completed",
  "agent.task.failed",
  "publishing.completed",
  "publishing.failed",
]);

/** Roles that sit in the CEO room and so do not walk there to report (mirrors the backend). */
const REPORTING_EXEMPT = new Set(["ceo", "coo"]);

function mergeState(employee: OfficeEmployee, event: OfficeEvent, hasCeo: boolean): OfficeEmployee {
  const payload = event.payload;
  const title = String(payload.title || payload.activity || employee.state?.activity || "");
  const taskType = String(payload.task_type || employee.current_task?.task_type || "");
  const now = event.created_at;
  const state = employee.state
    ? { ...employee.state }
    : {
        state: "IDLE",
        previous_state: "",
        task_id: null,
        activity: "",
        progress: null,
        detail: "",
        updated_at: now,
      };

  if (event.event_type === "agent.task.created") {
    state.previous_state = state.state;
    state.state = "THINKING";
    state.activity = title || "Task queued";
    state.task_id = event.task_id;
  } else if (event.event_type === "agent.task.started") {
    state.previous_state = state.state;
    state.state = TASK_STATE[taskType] || "WORKING";
    state.activity = title || "Working";
    state.task_id = event.task_id;
    state.progress = null;
  } else if (event.event_type === "agent.task.progress") {
    state.previous_state = state.state;
    state.state = TASK_STATE[taskType] || "WORKING";
    state.activity = title || state.activity;
    state.task_id = event.task_id;
    state.progress =
      typeof payload.progress === "number" ? Math.round(payload.progress) : state.progress;
  } else if (event.event_type === "agent.task.completed") {
    // done: walk to the CEO's desk to hand in the report (the backend times the visit out)
    const reports = hasCeo && !REPORTING_EXEMPT.has(employee.role_key);
    state.previous_state = state.state;
    state.state = reports ? "REPORTING" : "IDLE";
    state.activity = reports ? (title ? `Reporting to the CEO: ${title}` : "Reporting to the CEO") : "Task complete";
    state.progress = 100;
    state.detail = title;
  } else if (event.event_type === "agent.task.failed") {
    state.previous_state = state.state;
    state.state = "ERROR";
    state.activity = "Task failed";
    state.detail = String(payload.error || "");
  } else if (event.event_type === "approval.created") {
    state.previous_state = state.state;
    state.state = "WAITING_APPROVAL";
    state.activity = title || "Waiting for owner approval";
    state.detail = String(payload.risk_level || "");
  } else if (event.event_type === "approval.resolved") {
    state.previous_state = state.state;
    state.state = "THINKING";
    state.activity =
      payload.decision === "approved" ? "Approved; resuming work" : "Owner rejected the action";
  } else if (event.event_type === "agent.status.changed") {
    state.previous_state = state.state;
    state.state = String(payload.state || "IDLE");
    state.activity = String(payload.activity || title);
    state.detail = String(payload.detail || "");
  } else if (event.event_type === "agent.meeting.started") {
    state.previous_state = state.state;
    state.state = "IN_MEETING";
    state.activity = title || "In meeting";
    state.task_id = event.task_id;
  } else if (event.event_type === "agent.meeting.completed") {
    state.previous_state = state.state;
    state.state = "IDLE";
    state.activity = "Returned from meeting";
  } else if (event.event_type === "publishing.completed") {
    state.previous_state = state.state;
    state.state = "IDLE";
    state.activity = "Publishing completed";
  } else if (event.event_type === "publishing.failed") {
    state.previous_state = state.state;
    state.state = "ERROR";
    state.activity = "Publishing failed";
    state.detail = String((payload.errors as string[] | undefined)?.[0] || "");
  }
  state.updated_at = now;

  let position = employee.position;
  if (event.event_type === "agent.movement.requested" && position) {
    const to = payload.to as { x?: number; y?: number } | undefined;
    if (to && typeof to.x === "number" && typeof to.y === "number") {
      position = {
        ...position,
        target_x: to.x,
        target_y: to.y,
        is_moving: true,
      } satisfies OfficePosition;
    }
  }

  let current_task = employee.current_task;
  if (event.task_id) {
    if (event.event_type === "agent.task.created") {
      current_task = {
        id: event.task_id,
        title: title || "Assigned task",
        task_type: taskType || "general",
        status: "pending",
        priority: String(payload.priority || "normal"),
        started_at: null,
        completed_at: null,
        error: "",
      };
    } else if (event.event_type === "agent.task.started" && current_task) {
      current_task = { ...current_task, status: "running", started_at: now };
    } else if (event.event_type === "agent.task.completed" && current_task) {
      current_task = { ...current_task, status: "completed", completed_at: now };
    } else if (event.event_type === "agent.task.failed" && current_task) {
      current_task = {
        ...current_task,
        status: "failed",
        error: String(payload.error || ""),
      };
    }
  }

  return {
    ...employee,
    state,
    position,
    current_task,
    agent_status:
      event.event_type === "agent.status.changed"
        ? String(payload.status || employee.agent_status)
        : employee.agent_status,
  };
}

type OfficeStore = {
  snapshot: OfficeSnapshot | null;
  events: OfficeEvent[];
  lastSequence: number;
  status: OfficeSocketStatus;
  selectedEmployeeId: string | null;
  selectedRoomId: string | null;
  eventRevision: number;
  setSnapshot: (snapshot: OfficeSnapshot) => void;
  setStatus: (status: OfficeSocketStatus) => void;
  setSelectedEmployee: (id: string | null) => void;
  setSelectedRoom: (id: string | null) => void;
  applyEvent: (event: OfficeEvent) => void;
  applyEvents: (events: OfficeEvent[]) => void;
  selectEmployeeByAgent: (agentId: string | null) => void;
  reset: () => void;
};

export const useOfficeStore = create<OfficeStore>((set, get) => ({
  snapshot: null,
  events: [],
  lastSequence: 0,
  status: "idle",
  selectedEmployeeId: null,
  selectedRoomId: null,
  eventRevision: 0,
  setSnapshot: (snapshot) =>
    set((state) => {
      const selected =
        state.selectedEmployeeId &&
        snapshot.employees.some((employee) => employee.id === state.selectedEmployeeId)
          ? state.selectedEmployeeId
          : null;
      return {
        snapshot,
        lastSequence: Math.max(state.lastSequence, snapshot.sequence),
        selectedEmployeeId: selected,
        events:
          state.events.length > 0
            ? state.events
            : snapshot.recent_events.slice().sort((a, b) => a.sequence - b.sequence),
      };
    }),
  setStatus: (status) => set({ status }),
  setSelectedEmployee: (id) => set({ selectedEmployeeId: id }),
  setSelectedRoom: (id) => set({ selectedRoomId: id }),
  applyEvent: (event) => {
    const state = get();
    if (event.sequence <= state.lastSequence) return;
    const snapshot = state.snapshot;
    let employees = snapshot?.employees ?? [];
    if (snapshot && event.agent_id) {
      const hasCeo = employees.some((employee) => employee.role_key === "ceo");
      employees = employees.map((employee) =>
        employee.agent_id === event.agent_id ? mergeState(employee, event, hasCeo) : employee,
      );
    }
    let meetings = snapshot?.meetings ?? [];
    if (snapshot && event.event_type === "agent.meeting.started") {
      const meetingId = String(event.payload.meeting_id || "");
      if (meetingId) {
        meetings = meetings.some((meeting) => meeting.id === meetingId)
          ? meetings.map((meeting) =>
              meeting.id === meetingId ? { ...meeting, status: "in_progress" } : meeting,
            )
          : meetings;
      }
    }
    if (snapshot && event.event_type === "agent.meeting.completed") {
      const meetingId = String(event.payload.meeting_id || "");
      if (meetingId) {
        meetings = meetings.map((meeting) =>
          meeting.id === meetingId
            ? {
                ...meeting,
                status: "completed",
                summary: String(event.payload.summary || meeting.summary),
                completed_at: event.created_at,
              }
            : meeting,
        );
      }
    }
    const events = [...state.events, event].slice(-200);
    set({
      snapshot: snapshot ? { ...snapshot, employees, meetings } : snapshot,
      events,
      lastSequence: event.sequence,
      selectedEmployeeId:
        state.selectedEmployeeId && employees.some((item) => item.id === state.selectedEmployeeId)
          ? state.selectedEmployeeId
          : state.selectedEmployeeId,
      eventRevision: TERMINAL.has(event.event_type)
        ? state.eventRevision + 1
        : state.eventRevision,
    });
  },
  applyEvents: (events) => {
    const sorted = events.slice().sort((a, b) => a.sequence - b.sequence);
    for (const event of sorted) get().applyEvent(event);
  },
  selectEmployeeByAgent: (agentId) => {
    if (!agentId) return;
    const employee = get().snapshot?.employees.find((item) => item.agent_id === agentId);
    if (employee) set({ selectedEmployeeId: employee.id, selectedRoomId: employee.room_id });
  },
  reset: () =>
    set({
      snapshot: null,
      events: [],
      lastSequence: 0,
      status: "idle",
      selectedEmployeeId: null,
      selectedRoomId: null,
      eventRevision: 0,
    }),
}));
