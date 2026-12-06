"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  Building2,
  CalendarPlus,
  CheckCircle2,
  ClipboardList,
  Expand,
  Loader2,
  MapPin,
  Pause,
  Play,
  Radio,
  RefreshCw,
  Search,
  Send,
  Shirt,
  Sparkles,
  Users,
  Wifi,
  WifiOff,
} from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { OfficeCanvas } from "@/components/office/office-canvas";
import { CharacterPicker, OfficeCharacter } from "@/components/office/office-character";
import { CharacterLibraryPanel, PlacementInspector, type PlacementChange } from "@/components/office/office-placements";
import { useBusiness, useToast } from "@/components/providers";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  LoadingCard,
  Modal,
  PageHeader,
  Progress,
  Select,
  Textarea,
} from "@/components/ui";
import { del, get, patch, post } from "@/lib/api";
import { autoCharacterFor, characterFor, getCharacter, hasChosenCharacter } from "@/lib/office-characters";
import type {
  OfficeCommandInput,
  OfficeEmployee,
  OfficeEvent,
  OfficeMeeting,
  OfficePlacement,
  OfficeRoom,
  OfficeSnapshot,
} from "@/lib/office-types";
import { cn, formatCurrency, timeAgo, titleCase } from "@/lib/utils";
import { useOfficeSocket } from "@/hooks/use-office-socket";
import { useOfficeStore } from "@/stores/office-store";

const STATE_DOT: Record<string, string> = {
  IDLE: "bg-slate-400",
  THINKING: "bg-amber-300",
  WORKING: "bg-teal-300",
  RESEARCHING: "bg-sky-300",
  WRITING: "bg-violet-300",
  DESIGNING: "bg-pink-300",
  VIDEO_EDITING: "bg-orange-300",
  POSTING: "bg-emerald-300",
  REVIEWING: "bg-yellow-300",
  DEVELOPING: "bg-cyan-300",
  IN_MEETING: "bg-purple-300",
  WAITING_APPROVAL: "bg-amber-300",
  REPORTING: "bg-teal-300",
  ERROR: "bg-rose-400",
  PAUSED: "bg-slate-500",
};

function stateTone(state: string | undefined) {
  if (!state) return "neutral" as const;
  if (state === "ERROR") return "danger" as const;
  if (state === "WAITING_APPROVAL" || state === "PAUSED") return "warning" as const;
  if (state === "IDLE") return "neutral" as const;
  return "info" as const;
}

function eventLabel(event: OfficeEvent) {
  const payload = event.payload;
  const title = String(payload.title || payload.activity || "");
  if (event.event_type === "agent.task.started") return `${title || "Task"} started`;
  if (event.event_type === "agent.task.created") return `${title || "Task"} queued`;
  if (event.event_type === "agent.task.progress") return `${title || "Task"} in progress`;
  if (event.event_type === "agent.task.completed") return `${title || "Task"} completed`;
  if (event.event_type === "agent.task.failed") return `${title || "Task"} failed`;
  if (event.event_type === "approval.created") return `Approval requested: ${title}`;
  if (event.event_type === "approval.resolved")
    return `Approval ${String(payload.decision || "resolved")}`;
  if (event.event_type === "agent.meeting.started") return `Meeting: ${title}`;
  if (event.event_type === "agent.meeting.completed") return `Meeting completed: ${title}`;
  if (event.event_type === "agent.status.changed")
    return `${String(payload.activity || "Status changed")}`;
  if (event.event_type === "agent.movement.requested") return "Moved to a new station";
  if (event.event_type === "publishing.completed") return "Publishing completed";
  if (event.event_type === "publishing.failed") return "Publishing failed";
  if (event.event_type === "business.created") return "Business office initialized";
  if (event.event_type === "business.updated") return "Business details updated";
  if (event.event_type === "agent.created") return `${title || "New AI employee"} joined`;
  if (event.event_type === "agent.assigned") return "AI employee assigned to business";
  return titleCase(event.event_type);
}

function EmployeeRow({
  employee,
  active,
  roomName,
  onClick,
}: {
  employee: OfficeEmployee;
  active: boolean;
  roomName: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex w-full items-center gap-3 rounded-lg border px-2.5 py-2 text-left transition",
        active
          ? "border-teal-300/30 bg-teal-300/[0.08]"
          : "border-transparent hover:border-white/8 hover:bg-white/[0.04]",
      )}
    >
      <span className="size-8 shrink-0 overflow-hidden rounded-full bg-white/[0.06]">
        <OfficeCharacter character={characterFor(employee)} className="origin-top scale-[1.9]" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1.5">
          <span className="truncate text-xs font-medium text-white">{employee.name}</span>
          <span
            className={cn(
              "size-1.5 shrink-0 rounded-full",
              STATE_DOT[employee.state?.state || "IDLE"] || "bg-slate-400",
            )}
          />
        </span>
        <span className="block truncate text-[10px] text-slate-500">
          {employee.role_title} · {roomName}
        </span>
      </span>
    </button>
  );
}

// The 3D office pulls in three.js, so it is only loaded on this page and only in the browser.
const Office3D = dynamic(() => import("@/components/office/office-3d").then((module) => module.Office3D), {
  ssr: false,
  loading: () => (
    <div className="flex h-full items-center justify-center text-xs text-slate-500">Memuat kantor 3D…</div>
  ),
});

const VIEW_KEY = "karyawan-office-view";

export default function OfficePage() {
  // The office canvas only renders after the snapshot loads in the browser, so reading
  // localStorage here cannot cause a hydration mismatch.
  const [view, setView] = useState<"3d" | "2d">(() =>
    typeof window !== "undefined" && window.localStorage.getItem(VIEW_KEY) === "2d" ? "2d" : "3d",
  );
  const chooseView = (next: "3d" | "2d") => {
    setView(next);
    window.localStorage.setItem(VIEW_KEY, next);
  };
  const { businessId, business } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const snapshot = useOfficeStore((state) => state.snapshot);
  const status = useOfficeStore((state) => state.status);
  const events = useOfficeStore((state) => state.events);
  const lastSequence = useOfficeStore((state) => state.lastSequence);
  const selectedEmployeeId = useOfficeStore((state) => state.selectedEmployeeId);
  const selectedRoomId = useOfficeStore((state) => state.selectedRoomId);
  const setSnapshot = useOfficeStore((state) => state.setSnapshot);
  const setSelectedEmployee = useOfficeStore((state) => state.setSelectedEmployee);
  const setSelectedRoom = useOfficeStore((state) => state.setSelectedRoom);

  useOfficeSocket(businessId);

  const query = useQuery({
    queryKey: ["office", businessId],
    queryFn: () => get<OfficeSnapshot>(`/businesses/${businessId}/office`),
    enabled: Boolean(businessId),
    refetchInterval: 45_000,
  });

  useEffect(() => {
    if (query.data) setSnapshot(query.data);
  }, [query.data, setSnapshot]);

  const [search, setSearch] = useState("");
  const [meetingOpen, setMeetingOpen] = useState(false);
  const [expandOpen, setExpandOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [completingMeeting, setCompletingMeeting] = useState<OfficeMeeting | null>(null);
  const [meetingForm, setMeetingForm] = useState({
    title: "",
    agenda: "",
    participant_ids: [] as string[],
    scheduled_for: "",
    create_task: true,
  });
  const [expandForm, setExpandForm] = useState({
    name: "",
    zone_type: "department",
    department_key: "",
    color: "#5eead4",
    icon: "sparkles",
  });
  const [commandForm, setCommandForm] = useState<OfficeCommandInput>({
    title: "",
    instruction: "",
    task_type: "general",
    priority: "normal",
    execute: false,
  });
  const [completeSummary, setCompleteSummary] = useState("");
  const [characterOpen, setCharacterOpen] = useState(false);
  // placed library characters (Character Library panel): visual only, never agents
  const [selectedPlacementId, setSelectedPlacementId] = useState<string | null>(null);
  const [armedCharacter, setArmedCharacter] = useState<string | null>(null);
  const [movingPlacement, setMovingPlacement] = useState(false);
  const [swapOpen, setSwapOpen] = useState(false);

  const snapshotEmployees = snapshot?.employees;
  const snapshotRooms = snapshot?.rooms;
  const employees = useMemo(() => snapshotEmployees ?? [], [snapshotEmployees]);
  const rooms = useMemo(() => snapshotRooms ?? [], [snapshotRooms]);
  const meetings = snapshot?.meetings ?? [];
  const selectedEmployee = employees.find((employee) => employee.id === selectedEmployeeId) ?? null;
  const selectedRoom = rooms.find((room) => room.id === selectedRoomId) ?? null;
  const placements = useMemo(() => snapshot?.placements ?? [], [snapshot?.placements]);
  const selectedPlacement = placements.find((item) => item.id === selectedPlacementId) ?? null;
  const linkedEmployeeIds = useMemo(
    () => new Set(placements.map((item) => item.employee_id).filter(Boolean) as string[]),
    [placements],
  );
  const roomById = useMemo(() => new Map(rooms.map((room) => [room.id, room])), [rooms]);
  const employeeByAgent = useMemo(
    () => new Map(employees.map((employee) => [employee.agent_id, employee])),
    [employees],
  );

  const counts = useMemo(() => {
    let working = 0;
    let idle = 0;
    let meetingsCount = 0;
    let errors = 0;
    let paused = 0;
    for (const employee of employees) {
      const state = employee.state?.state || "IDLE";
      if (state === "IN_MEETING") meetingsCount += 1;
      else if (state === "ERROR") errors += 1;
      else if (state === "IDLE") idle += 1;
      else if (state === "PAUSED") paused += 1;
      else working += 1;
    }
    return { working, idle, meetings: meetingsCount, errors, paused };
  }, [employees]);

  const filteredEmployees = useMemo(() => {
    const needle = search.trim().toLowerCase();
    if (!needle) return employees;
    return employees.filter((employee) =>
      `${employee.name} ${employee.role_title} ${employee.department_key}`
        .toLowerCase()
        .includes(needle),
    );
  }, [employees, search]);

  const activeMeetings = meetings.filter(
    (meeting) => meeting.status === "in_progress" || meeting.status === "scheduled",
  );

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["office", businessId] });
  };

  const moveMutation = useMutation({
    mutationFn: ({ employeeId, x, y }: { employeeId: string; x: number; y: number }) =>
      post<{ movement_id: string; status: string }>(
        `/businesses/${businessId}/office/employees/${employeeId}/move`,
        { target_x: x, target_y: y, reason: "owner_click" },
      ),
    onError: (error) => {
      toast({ title: "Could not dispatch employee", description: error.message, tone: "error" });
    },
  });

  const commandMutation = useMutation({
    mutationFn: (input: OfficeCommandInput) =>
      post<{ task_id: string; status: string; execution_status: string | null; error: string }>(
        `/businesses/${businessId}/office/employees/${selectedEmployeeId}/command`,
        input,
      ),
    onSuccess: (result) => {
      toast({
        title: "Task assigned",
        description: result.error || `Task ${result.task_id.slice(0, 8)} is ${result.status}.`,
        tone: "success",
      });
      setCommandOpen(false);
      setCommandForm({
        title: "",
        instruction: "",
        task_type: "general",
        priority: "normal",
        execute: false,
      });
      refresh();
    },
    onError: (error) => {
      toast({ title: "Could not assign task", description: error.message, tone: "error" });
    },
  });

  const statusMutation = useMutation({
    mutationFn: ({ employeeId, next }: { employeeId: string; next: "active" | "paused" }) =>
      post<{ message: string }>(`/businesses/${businessId}/office/employees/${employeeId}/status`, {
        status: next,
        reason: "Changed by owner in AI Business City",
      }),
    onSuccess: (result) => {
      toast({ title: result.message, tone: "success" });
      refresh();
    },
    onError: (error) => {
      toast({ title: "Could not change status", description: error.message, tone: "error" });
    },
  });

  // Placed library characters. Visual only: no agent is created, activated or changed.
  const placeMutation = useMutation({
    mutationFn: (input: { character_id: string; room_id: string; x: number; y: number }) =>
      post<OfficePlacement>(`/businesses/${businessId}/office/placements`, input),
    onSuccess: (created) => {
      toast({ title: `${created.character_id} ditaruh di kantor`, tone: "success" });
      setArmedCharacter(null);
      setSelectedEmployee(null);
      setSelectedPlacementId(created.id);
      refresh();
    },
    onError: (error) => {
      toast({ title: "Gagal menaruh karakter", description: error.message, tone: "error" });
    },
  });

  const placementMutation = useMutation({
    mutationFn: ({ id, change }: { id: string; change: PlacementChange & { room_id?: string; x?: number; y?: number } }) =>
      patch<OfficePlacement>(`/businesses/${businessId}/office/placements/${id}`, change),
    onSuccess: () => {
      setMovingPlacement(false);
      setSwapOpen(false);
      refresh();
    },
    onError: (error) => {
      toast({ title: "Gagal mengubah karakter", description: error.message, tone: "error" });
    },
  });

  const removePlacementMutation = useMutation({
    mutationFn: (id: string) => del<{ message: string }>(`/businesses/${businessId}/office/placements/${id}`),
    onSuccess: () => {
      toast({ title: "Karakter dihapus dari kantor", tone: "success" });
      setSelectedPlacementId(null);
      setMovingPlacement(false);
      refresh();
    },
    onError: (error) => {
      toast({ title: "Gagal menghapus karakter", description: error.message, tone: "error" });
    },
  });

  const roomAt = (x: number, y: number) =>
    snapshot?.rooms.find((item) => x >= item.x && x < item.x + item.width && y >= item.y && y < item.y + item.height);

  const selectEmployee = (id: string | null) => {
    setSelectedEmployee(id);
    if (id) {
      setSelectedPlacementId(null);
      setMovingPlacement(false);
    }
  };

  const selectPlacement = (id: string | null) => {
    setSelectedPlacementId(id);
    setMovingPlacement(false);
    if (id) {
      setSelectedEmployee(null);
      setArmedCharacter(null);
    }
  };

  const dropCharacter = (characterId: string, x: number, y: number, roomId: string) => {
    if (!getCharacter(characterId)) return;
    placeMutation.mutate({ character_id: characterId, room_id: roomId, x, y });
  };

  // Visual only: swaps which library character the employee wears; the AI agent is untouched.
  const appearanceMutation = useMutation({
    mutationFn: ({ employeeId, spriteKey }: { employeeId: string; spriteKey: string }) =>
      patch<{ message: string }>(`/businesses/${businessId}/office/employees/${employeeId}/appearance`, {
        sprite_key: spriteKey,
      }),
    onSuccess: () => {
      toast({ title: "Karakter diperbarui", tone: "success" });
      setCharacterOpen(false);
      refresh();
    },
    onError: (error) => {
      toast({ title: "Gagal mengganti karakter", description: error.message, tone: "error" });
    },
  });

  const meetingMutation = useMutation({
    mutationFn: () =>
      post<OfficeMeeting>(`/businesses/${businessId}/office/meetings`, {
        title: meetingForm.title,
        agenda: meetingForm.agenda,
        participant_ids: meetingForm.participant_ids,
        scheduled_for: meetingForm.scheduled_for
          ? new Date(meetingForm.scheduled_for).toISOString()
          : null,
        create_task: meetingForm.create_task,
      }),
    onSuccess: (meeting) => {
      toast({
        title: "Meeting created",
        description: `${meeting.title} · ${meeting.participants.length} participants`,
        tone: "success",
      });
      setMeetingOpen(false);
      setMeetingForm({
        title: "",
        agenda: "",
        participant_ids: [],
        scheduled_for: "",
        create_task: true,
      });
      refresh();
    },
    onError: (error) => {
      toast({ title: "Could not start meeting", description: error.message, tone: "error" });
    },
  });

  const completeMeetingMutation = useMutation({
    mutationFn: () =>
      post<OfficeMeeting>(
        `/businesses/${businessId}/office/meetings/${completingMeeting?.id}/complete`,
        { summary: completeSummary },
      ),
    onSuccess: (meeting) => {
      toast({ title: "Meeting completed", description: meeting.title, tone: "success" });
      setCompletingMeeting(null);
      setCompleteSummary("");
      refresh();
    },
    onError: (error) => {
      toast({ title: "Could not complete meeting", description: error.message, tone: "error" });
    },
  });

  const expandMutation = useMutation({
    mutationFn: () =>
      post<{ room: OfficeRoom; snapshot: OfficeSnapshot }>(
        `/businesses/${businessId}/office/expand`,
        {
          ...expandForm,
          department_key: expandForm.department_key || null,
        },
      ),
    onSuccess: (result) => {
      toast({
        title: "Office expanded",
        description: `${result.room.name} was added to the floor plan.`,
        tone: "success",
      });
      setSnapshot(result.snapshot);
      setExpandOpen(false);
      setExpandForm({
        name: "",
        zone_type: "department",
        department_key: "",
        color: "#5eead4",
        icon: "sparkles",
      });
      refresh();
    },
    onError: (error) => {
      toast({ title: "Could not expand office", description: error.message, tone: "error" });
    },
  });

  const handleFloorClick = (x: number, y: number) => {
    if (!snapshot) return;
    if (armedCharacter) {
      const room = roomAt(x, y);
      if (room) placeMutation.mutate({ character_id: armedCharacter, room_id: room.id, x: x + 0.5, y: y + 0.5 });
      return;
    }
    if (movingPlacement && selectedPlacement) {
      const room = roomAt(x, y);
      if (room) placementMutation.mutate({ id: selectedPlacement.id, change: { room_id: room.id, x: x + 0.5, y: y + 0.5 } });
      return;
    }
    if (!selectedEmployee) {
      const room = snapshot.rooms.find(
        (item) =>
          x >= item.x && x < item.x + item.width && y >= item.y && y < item.y + item.height,
      );
      setSelectedRoom(room?.id ?? null);
      return;
    }
    const tile = snapshot.tiles.find((item) => item.x === x && item.y === y);
    if (!tile?.is_walkable) return;
    moveMutation.mutate({ employeeId: selectedEmployee.id, x: x + 0.5, y: y + 0.5 });
  };

  const connection = {
    idle: { label: "Offline", tone: "neutral" as const, icon: WifiOff },
    connecting: { label: "Connecting", tone: "warning" as const, icon: Loader2 },
    live: { label: "Live", tone: "success" as const, icon: Wifi },
    reconnecting: { label: "Reconnecting", tone: "warning" as const, icon: Loader2 },
    offline: { label: "Offline", tone: "danger" as const, icon: WifiOff },
  }[status];
  const ConnectionIcon = connection.icon;

  if (!businessId) {
    return (
      <EmptyState
        icon={<Building2 className="size-5" />}
        title="Create a business to build its office"
        description="AI Business City uses your real business, agents, tasks and meetings. Create a business first."
        action={
          <Link href="/businesses">
            <Button>Go to businesses</Button>
          </Link>
        }
      />
    );
  }

  if (!snapshot) {
    if (query.isError) {
      return (
        <EmptyState
          icon={<AlertTriangle className="size-5" />}
          title="Could not load the office"
          description={query.error.message}
          action={
            <Button variant="secondary" onClick={refresh}>
              Try again
            </Button>
          }
        />
      );
    }
    return <LoadingCard label="Opening AI Business City" />;
  }

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="AI Business City"
        title="Your workforce, in one room."
        description={`Live isometric view of ${business?.name ?? snapshot.building.name}. Employees, tasks, approvals, movement and meetings are backed by real records — not animations.`}
        actions={
          <>
            <Badge tone={connection.tone}>
              <ConnectionIcon className={cn("size-3", status === "connecting" && "animate-spin")} />
              {connection.label}
            </Badge>
            <Button variant="secondary" size="sm" onClick={refresh} loading={query.isFetching}>
              <RefreshCw className="size-3.5" />
              Sync
            </Button>
            <Button variant="outline" size="sm" onClick={() => setMeetingOpen(true)}>
              <CalendarPlus className="size-3.5" />
              Meeting
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setExpandOpen(true)}>
              <Expand className="size-3.5" />
              Expand
            </Button>
          </>
        }
      />

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_370px]">
        <Card className="overflow-hidden">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-white/8 px-4 py-3">
            <div className="flex items-center gap-2">
              <span className="flex size-8 items-center justify-center rounded-lg bg-teal-300/10 text-teal-300">
                <Building2 className="size-4" />
              </span>
              <div>
                <p className="text-xs font-semibold text-white">{snapshot.building.name}</p>
                <p className="text-[10px] text-slate-500">
                  {snapshot.floor.name} · {snapshot.rooms.length} rooms ·{" "}
                  {snapshot.employees.length} employees
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="accent">
                <span className="size-1.5 rounded-full bg-teal-300" />
                {counts.working} working
              </Badge>
              <Badge tone="neutral">{counts.idle} idle</Badge>
              {counts.meetings > 0 ? (
                <Badge tone="warning">{counts.meetings} in meetings</Badge>
              ) : null}
              {counts.errors > 0 ? <Badge tone="danger">{counts.errors} errors</Badge> : null}
            </div>
            <div className="ml-auto flex items-center gap-3">
              <div className="flex rounded-lg border border-white/10 bg-white/5 p-0.5 text-[10px] font-semibold">
                {(["3d", "2d"] as const).map((option) => (
                  <button
                    key={option}
                    type="button"
                    onClick={() => chooseView(option)}
                    className={`rounded-md px-2.5 py-1 transition ${
                      view === option ? "bg-teal-400/20 text-teal-200" : "text-slate-400 hover:text-white"
                    }`}
                  >
                    {option === "3d" ? "3D" : "2D (ringan)"}
                  </button>
                ))}
              </div>
              <span className="hidden items-center gap-1.5 text-[10px] text-slate-500 sm:flex">
                <Radio className="size-3 text-teal-300" />
                sequence {lastSequence}
              </span>
            </div>
          </div>

          <div className="h-[min(72vh,780px)] min-h-[480px] w-full bg-[radial-gradient(circle_at_50%_0%,#102a31_0%,#070c0f_62%)]">
            {view === "3d" ? (
              <Office3D
                snapshot={snapshot}
                selectedEmployeeId={selectedEmployeeId}
                selectedRoomId={selectedRoomId}
                selectedPlacementId={selectedPlacementId}
                onSelectEmployee={selectEmployee}
                onSelectRoom={setSelectedRoom}
                onFloorClick={handleFloorClick}
                onSelectPlacement={selectPlacement}
                onDropCharacter={dropCharacter}
                onUnsupported={() => chooseView("2d")}
              />
            ) : (
              <OfficeCanvas
                snapshot={snapshot}
                selectedEmployeeId={selectedEmployeeId}
                selectedRoomId={selectedRoomId}
                onSelectEmployee={setSelectedEmployee}
                onSelectRoom={setSelectedRoom}
                onFloorClick={handleFloorClick}
              />
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3 border-t border-white/8 px-4 py-2.5 text-[10px] text-slate-500">
            <span className="flex items-center gap-1.5">
              <MapPin className="size-3 text-teal-300/70" />
              Click a room label to inspect it
            </span>
            <span className="flex items-center gap-1.5">
              <Users className="size-3 text-teal-300/70" />
              Select an employee, then click a floor tile to dispatch them
            </span>
            <span className="ml-auto hidden sm:inline">
              {view === "3d" ? "Lantai 1: ruang umum · Lantai 2: departemen" : "Tampilan 2D ringan"}
            </span>
          </div>
        </Card>

        <div className="min-w-0 space-y-4">
          {view === "3d" ? (
            <Card className="p-3">
              <div className="mb-2 flex items-center justify-between gap-2 px-1">
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-300">
                  Character Library
                </p>
                <span className="text-[10px] text-slate-500">{placements.length}/80 ditaruh</span>
              </div>
              {selectedPlacement ? (
                <div className="mb-3 rounded-xl border border-teal-400/20 bg-teal-400/[0.04] p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <p className="text-[10px] uppercase tracking-[0.14em] text-teal-200/80">Karakter terpilih</p>
                    <button type="button" className="text-[10px] text-slate-500 hover:text-white" onClick={() => selectPlacement(null)}>
                      Tutup
                    </button>
                  </div>
                  <PlacementInspector
                    key={selectedPlacement.id}
                    placement={selectedPlacement}
                    room={roomById.get(selectedPlacement.room_id)}
                    employees={employees}
                    linkedIds={linkedEmployeeIds}
                    busy={placementMutation.isPending || removePlacementMutation.isPending}
                    moving={movingPlacement}
                    onChange={(change) => placementMutation.mutate({ id: selectedPlacement.id, change })}
                    onSwap={() => setSwapOpen(true)}
                    onMove={() => setMovingPlacement((value) => !value)}
                    onRemove={() => removePlacementMutation.mutate(selectedPlacement.id)}
                  />
                </div>
              ) : null}
              <CharacterLibraryPanel
                armed={armedCharacter}
                onArm={(id) => {
                  setArmedCharacter(id);
                  if (id) {
                    setSelectedEmployee(null);
                    setMovingPlacement(false);
                  }
                }}
                placedCount={placements.length}
                limit={80}
              />
            </Card>
          ) : null}
          <Card className="p-3">
            <div className="mb-2 flex items-center justify-between gap-2 px-1">
              <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-300">
                Roster
              </p>
              <span className="text-[10px] text-slate-500">{filteredEmployees.length}</span>
            </div>
            <div className="relative mb-2">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-slate-500" />
              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search employees"
                className="h-9 pl-8 text-xs"
              />
            </div>
            <div className="max-h-64 space-y-0.5 overflow-y-auto pr-0.5">
              {filteredEmployees.length === 0 ? (
                <p className="px-2 py-4 text-xs text-slate-500">No employees match.</p>
              ) : (
                filteredEmployees.map((employee) => (
                  <EmployeeRow
                    key={employee.id}
                    employee={employee}
                    active={employee.id === selectedEmployeeId}
                    roomName={roomById.get(employee.room_id ?? "")?.name ?? "Unassigned"}
                    onClick={() => {
                      setSelectedEmployee(employee.id);
                      setSelectedRoom(employee.room_id);
                      setCommandOpen(false);
                    }}
                  />
                ))
              )}
            </div>
          </Card>

          <Card className="p-4">
            {selectedEmployee ? (
              <div className="space-y-4">
                <div className="flex items-start gap-3">
                  <button
                    type="button"
                    onClick={() => setCharacterOpen(true)}
                    title="Ganti karakter"
                    className="group relative h-16 w-12 shrink-0 rounded-xl border border-white/10 bg-white/[0.04] p-0.5 transition hover:border-teal-300/40"
                  >
                    <OfficeCharacter character={characterFor(selectedEmployee)} priority />
                    <Shirt className="absolute -bottom-1 -right-1 size-4 rounded-full bg-slate-900 p-0.5 text-teal-300 opacity-0 transition group-hover:opacity-100" />
                  </button>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-semibold text-white">
                      {selectedEmployee.name}
                    </p>
                    <p className="truncate text-[11px] text-slate-400">
                      {selectedEmployee.role_title} · {selectedEmployee.department_key}
                    </p>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      <Badge tone={stateTone(selectedEmployee.state?.state)}>
                        {titleCase(selectedEmployee.state?.state || "IDLE")}
                      </Badge>
                      <Badge tone={selectedEmployee.agent_status === "active" ? "success" : "warning"}>
                        {selectedEmployee.agent_status}
                      </Badge>
                    </div>
                  </div>
                </div>

                <div className="rounded-lg border border-white/8 bg-black/20 p-3">
                  <p className="text-[10px] uppercase tracking-[0.14em] text-slate-500">
                    Current activity
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-slate-200">
                    {selectedEmployee.state?.activity || "No activity reported."}
                  </p>
                  {selectedEmployee.current_task ? (
                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                      <Badge tone="info">{titleCase(selectedEmployee.current_task.status)}</Badge>
                      <span className="truncate text-[10px] text-slate-500">
                        {selectedEmployee.current_task.title}
                      </span>
                    </div>
                  ) : null}
                  {selectedEmployee.state?.progress != null ? (
                    <Progress value={selectedEmployee.state.progress} className="mt-2" />
                  ) : null}
                  {selectedEmployee.state?.detail ? (
                    <p className="mt-2 text-[10px] leading-relaxed text-slate-500">
                      {selectedEmployee.state.detail}
                    </p>
                  ) : null}
                </div>

                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  <div className="rounded-lg border border-white/8 bg-white/[0.03] p-2.5">
                    <p className="text-slate-500">Room</p>
                    <p className="mt-0.5 truncate text-slate-200">
                      {roomById.get(selectedEmployee.room_id ?? "")?.name ?? "Unassigned"}
                    </p>
                  </div>
                  <div className="rounded-lg border border-white/8 bg-white/[0.03] p-2.5">
                    <p className="text-slate-500">Model</p>
                    <p className="mt-0.5 truncate text-slate-200">
                      {selectedEmployee.provider}/{selectedEmployee.model}
                    </p>
                  </div>
                  <div className="rounded-lg border border-white/8 bg-white/[0.03] p-2.5">
                    <p className="text-slate-500">Completed</p>
                    <p className="mt-0.5 text-slate-200">
                      {selectedEmployee.performance.tasks_completed} tasks
                    </p>
                  </div>
                  <div className="rounded-lg border border-white/8 bg-white/[0.03] p-2.5">
                    <p className="text-slate-500">AI cost</p>
                    <p className="mt-0.5 text-slate-200">
                      {formatCurrency(selectedEmployee.performance.total_cost_usd)}
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    className="flex-1"
                    onClick={() => setCommandOpen((open) => !open)}
                  >
                    <Send className="size-3.5" />
                    Assign task
                  </Button>
                  <Button
                    size="sm"
                    variant={selectedEmployee.agent_status === "paused" ? "secondary" : "danger"}
                    loading={statusMutation.isPending}
                    onClick={() =>
                      statusMutation.mutate({
                        employeeId: selectedEmployee.id,
                        next: selectedEmployee.agent_status === "paused" ? "active" : "paused",
                      })
                    }
                  >
                    {selectedEmployee.agent_status === "paused" ? (
                      <Play className="size-3.5" />
                    ) : (
                      <Pause className="size-3.5" />
                    )}
                    {selectedEmployee.agent_status === "paused" ? "Resume" : "Pause"}
                  </Button>
                </div>

                {commandOpen ? (
                  <form
                    className="space-y-2.5 rounded-lg border border-teal-300/15 bg-teal-300/[0.03] p-3"
                    onSubmit={(event) => {
                      event.preventDefault();
                      commandMutation.mutate(commandForm);
                    }}
                  >
                    <Field label="Task title">
                      <Input
                        value={commandForm.title}
                        onChange={(event) =>
                          setCommandForm((current) => ({ ...current, title: event.target.value }))
                        }
                        placeholder={`${selectedEmployee.name.split(" ")[0]} task`}
                        required
                        minLength={2}
                      />
                    </Field>
                    <div className="grid grid-cols-2 gap-2">
                      <Field label="Type">
                        <Select
                          value={commandForm.task_type}
                          onChange={(event) =>
                            setCommandForm((current) => ({
                              ...current,
                              task_type: event.target.value,
                            }))
                          }
                        >
                          {[
                            "general",
                            "research",
                            "content_plan",
                            "script",
                            "copy",
                            "seo",
                            "thumbnail",
                            "video_edit",
                            "social_media",
                            "finance",
                            "qa",
                          ].map((type) => (
                            <option key={type} value={type}>
                              {titleCase(type)}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      <Field label="Priority">
                        <Select
                          value={commandForm.priority}
                          onChange={(event) =>
                            setCommandForm((current) => ({
                              ...current,
                              priority: event.target.value as OfficeCommandInput["priority"],
                            }))
                          }
                        >
                          {["low", "normal", "high", "urgent"].map((priority) => (
                            <option key={priority} value={priority}>
                              {titleCase(priority)}
                            </option>
                          ))}
                        </Select>
                      </Field>
                    </div>
                    <Field label="Instruction">
                      <Textarea
                        value={commandForm.instruction}
                        onChange={(event) =>
                          setCommandForm((current) => ({
                            ...current,
                            instruction: event.target.value,
                          }))
                        }
                        placeholder="What should this AI employee do?"
                        className="min-h-20"
                      />
                    </Field>
                    <label className="flex items-start gap-2 text-[11px] text-slate-400">
                      <input
                        type="checkbox"
                        checked={commandForm.execute}
                        onChange={(event) =>
                          setCommandForm((current) => ({
                            ...current,
                            execute: event.target.checked,
                          }))
                        }
                        className="mt-0.5 accent-teal-300"
                      />
                      Execute immediately. Requires a configured AI provider; otherwise the task
                      stays queued.
                    </label>
                    <Button
                      type="submit"
                      size="sm"
                      className="w-full"
                      loading={commandMutation.isPending}
                      disabled={!commandForm.title.trim()}
                    >
                      <Send className="size-3.5" />
                      Create task record
                    </Button>
                  </form>
                ) : null}

                <div>
                  <p className="mb-1.5 text-[10px] uppercase tracking-[0.14em] text-slate-500">
                    Capabilities
                  </p>
                  <div className="flex flex-wrap gap-1">
                    {selectedEmployee.capabilities.length ? (
                      selectedEmployee.capabilities.slice(0, 6).map((capability) => (
                        <Badge key={capability}>{titleCase(capability)}</Badge>
                      ))
                    ) : (
                      <span className="text-[11px] text-slate-500">No capabilities recorded.</span>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between text-[10px] text-slate-500">
                  <span>{selectedEmployee.description || "No agent bio recorded."}</span>
                </div>
                <Link
                  href="/agents"
                  className="flex items-center gap-1 text-[11px] text-teal-300 hover:text-teal-200"
                >
                  Open employee records
                  <CheckCircle2 className="size-3" />
                </Link>
              </div>
            ) : selectedRoom ? (
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="text-sm font-semibold text-white">{selectedRoom.name}</p>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      {titleCase(selectedRoom.zone_type)} · {selectedRoom.capacity} capacity
                    </p>
                  </div>
                  <Badge tone={selectedRoom.is_expandable ? "accent" : "neutral"}>
                    {selectedRoom.employee_count} staffed
                  </Badge>
                </div>
                <p className="text-xs leading-relaxed text-slate-400">
                  {selectedRoom.description || "No room description recorded."}
                </p>
                <div className="space-y-1">
                  {employees
                    .filter((employee) => employee.room_id === selectedRoom.id)
                    .map((employee) => (
                      <button
                        key={employee.id}
                        type="button"
                        onClick={() => {
                          setSelectedEmployee(employee.id);
                          setSelectedRoom(employee.room_id);
                        }}
                        className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[11px] text-slate-300 hover:bg-white/5"
                      >
                        <span
                          className={cn(
                            "size-1.5 rounded-full",
                            STATE_DOT[employee.state?.state || "IDLE"],
                          )}
                        />
                        {employee.name}
                        <span className="ml-auto text-slate-500">{employee.role_title}</span>
                      </button>
                    ))}
                  {employees.every((employee) => employee.room_id !== selectedRoom.id) ? (
                    <p className="text-[11px] text-slate-500">No employees assigned to this room.</p>
                  ) : null}
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  className="w-full"
                  onClick={() => setExpandOpen(true)}
                >
                  <Expand className="size-3.5" />
                  Add a new room
                </Button>
              </div>
            ) : (
              <div className="flex min-h-40 flex-col items-center justify-center text-center">
                <span className="flex size-10 items-center justify-center rounded-xl bg-white/5 text-teal-300">
                  <Sparkles className="size-5" />
                </span>
                <p className="mt-3 text-sm font-medium text-white">Select an employee</p>
                <p className="mt-1 max-w-xs text-xs leading-relaxed text-slate-400">
                  Click a character or a roster row to inspect real state, tasks and performance.
                  Then click a floor tile to dispatch them.
                </p>
              </div>
            )}
          </Card>

          {activeMeetings.length > 0 ? (
            <Card className="p-4">
              <div className="mb-2 flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-300">
                  Meetings
                </p>
                <Badge tone="warning">{activeMeetings.length}</Badge>
              </div>
              <div className="space-y-2">
                {activeMeetings.slice(0, 4).map((meeting) => (
                  <div
                    key={meeting.id}
                    className="rounded-lg border border-white/8 bg-white/[0.03] p-2.5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-xs font-medium text-white">{meeting.title}</p>
                      <Badge tone="warning">{titleCase(meeting.status)}</Badge>
                    </div>
                    <p className="mt-1 text-[10px] text-slate-500">
                      {meeting.participants.length} participants
                    </p>
                    {meeting.status === "in_progress" ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="mt-1 h-6 px-1.5 text-[10px]"
                        onClick={() => {
                          setCompletingMeeting(meeting);
                          setCompleteSummary("");
                        }}
                      >
                        <CheckCircle2 className="size-3" />
                        Complete
                      </Button>
                    ) : null}
                  </div>
                ))}
              </div>
            </Card>
          ) : null}
        </div>
      </div>

      <Card className="p-4">
        <div className="mb-3 flex items-center justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-300">
              Live activity
            </p>
            <p className="mt-0.5 text-[11px] text-slate-500">
              Persisted workspace events, replayable after reconnect.
            </p>
          </div>
          <Badge tone="accent">
            <Activity className="size-3" />
            {events.length} buffered
          </Badge>
        </div>
        <div className="max-h-64 space-y-1 overflow-y-auto">
          {events.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-500">
              No office events yet. Assign a task, pause an employee or start a meeting.
            </p>
          ) : (
            events
              .slice(-14)
              .reverse()
              .map((event) => {
                const employee = event.agent_id ? employeeByAgent.get(event.agent_id) : null;
                return (
                  <div
                    key={event.event_id}
                    className="flex items-center gap-3 rounded-lg border border-white/5 px-3 py-2 text-[11px]"
                  >
                    <span className="flex size-6 shrink-0 items-center justify-center rounded-md bg-white/5 text-teal-300">
                      <ClipboardList className="size-3" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-slate-200">{eventLabel(event)}</span>
                      <span className="block truncate text-[10px] text-slate-500">
                        {employee ? `${employee.name} · ` : ""}
                        {event.event_type}
                      </span>
                    </span>
                    <span className="shrink-0 text-[10px] text-slate-500">
                      {timeAgo(event.created_at)}
                    </span>
                  </div>
                );
              })
          )}
        </div>
      </Card>

      <Modal
        open={meetingOpen}
        onClose={() => setMeetingOpen(false)}
        title="Start a leadership meeting"
        description="Creates a real meeting record and, by default, a real assigned task for the COO."
        wide
      >
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            meetingMutation.mutate();
          }}
        >
          <Field label="Meeting title">
            <Input
              value={meetingForm.title}
              onChange={(event) =>
                setMeetingForm((current) => ({ ...current, title: event.target.value }))
              }
              placeholder="Weekly growth review"
              required
            />
          </Field>
          <Field label="Agenda">
            <Textarea
              value={meetingForm.agenda}
              onChange={(event) =>
                setMeetingForm((current) => ({ ...current, agenda: event.target.value }))
              }
              placeholder="What should the leadership team review?"
            />
          </Field>
          <Field label="Scheduled for" hint="Leave empty to start immediately.">
            <Input
              type="datetime-local"
              value={meetingForm.scheduled_for}
              onChange={(event) =>
                setMeetingForm((current) => ({
                  ...current,
                  scheduled_for: event.target.value,
                }))
              }
            />
          </Field>
          <div>
            <p className="mb-2 text-xs font-medium text-slate-300">
              Participants{" "}
              <span className="font-normal text-slate-500">
                (leave empty for leadership defaults)
              </span>
            </p>
            <div className="grid max-h-48 gap-1 overflow-y-auto rounded-lg border border-white/8 p-2 sm:grid-cols-2">
              {employees.map((employee) => (
                <label
                  key={employee.id}
                  className="flex items-center gap-2 rounded-md px-1.5 py-1 text-[11px] text-slate-300 hover:bg-white/5"
                >
                  <input
                    type="checkbox"
                    checked={meetingForm.participant_ids.includes(employee.id)}
                    onChange={(event) =>
                      setMeetingForm((current) => ({
                        ...current,
                        participant_ids: event.target.checked
                          ? [...current.participant_ids, employee.id]
                          : current.participant_ids.filter((id) => id !== employee.id),
                      }))
                    }
                    className="accent-teal-300"
                  />
                  <span className="truncate">
                    {employee.name} · {employee.role_title}
                  </span>
                </label>
              ))}
            </div>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={meetingForm.create_task}
              onChange={(event) =>
                setMeetingForm((current) => ({ ...current, create_task: event.target.checked }))
              }
              className="accent-teal-300"
            />
            Create an assigned meeting task
          </label>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => setMeetingOpen(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              loading={meetingMutation.isPending}
              disabled={meetingForm.title.trim().length < 2}
            >
              <CalendarPlus className="size-4" />
              Create meeting
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={Boolean(completingMeeting)}
        onClose={() => setCompletingMeeting(null)}
        title="Complete meeting"
        description={completingMeeting?.title}
      >
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            completeMeetingMutation.mutate();
          }}
        >
          <Field label="Meeting summary" hint="Stored with the meeting record and shown to staff.">
            <Textarea
              value={completeSummary}
              onChange={(event) => setCompleteSummary(event.target.value)}
              placeholder="Decisions, owners and next steps"
              required
            />
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => setCompletingMeeting(null)}>
              Cancel
            </Button>
            <Button
              type="submit"
              loading={completeMeetingMutation.isPending}
              disabled={!completeSummary.trim()}
            >
              <CheckCircle2 className="size-4" />
              Complete meeting
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={characterOpen && Boolean(selectedEmployee)}
        onClose={() => setCharacterOpen(false)}
        title={selectedEmployee ? `Karakter ${selectedEmployee.name}` : "Karakter"}
        description="Pilih dari 40 karakter di Character Asset Library. Hanya tampilan: tugas dan kemampuan agen tidak berubah."
        wide
      >
        {selectedEmployee ? (
          <CharacterPicker
            value={characterFor(selectedEmployee)}
            automatic={autoCharacterFor(selectedEmployee)}
            chosen={hasChosenCharacter(selectedEmployee)}
            busy={appearanceMutation.isPending}
            onPick={(character) =>
              appearanceMutation.mutate({ employeeId: selectedEmployee.id, spriteKey: character?.id ?? "auto" })
            }
          />
        ) : null}
      </Modal>

      <Modal
        open={swapOpen && Boolean(selectedPlacement)}
        onClose={() => setSwapOpen(false)}
        title="Ganti karakter"
        description="Posisi, aktivitas dan tautan tetap. Hanya tampilan."
        wide
      >
        {selectedPlacement ? (
          <CharacterPicker
            value={getCharacter(selectedPlacement.character_id)}
            chosen
            busy={placementMutation.isPending}
            onPick={(character) => {
              if (character) placementMutation.mutate({ id: selectedPlacement.id, change: { character_id: character.id } });
              else setSwapOpen(false);
            }}
          />
        ) : null}
      </Modal>

      <Modal
        open={expandOpen}
        onClose={() => setExpandOpen(false)}
        title="Expand the office"
        description="Adds a real room, floor tiles and workstations to this business office."
      >
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            expandMutation.mutate();
          }}
        >
          <Field label="Room name">
            <Input
              value={expandForm.name}
              onChange={(event) =>
                setExpandForm((current) => ({ ...current, name: event.target.value }))
              }
              placeholder="Innovation lab"
              required
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Zone type">
              <Select
                value={expandForm.zone_type}
                onChange={(event) =>
                  setExpandForm((current) => ({ ...current, zone_type: event.target.value }))
                }
              >
                <option value="department">Department</option>
                <option value="office">Office</option>
                <option value="common">Common</option>
                <option value="production">Production</option>
              </Select>
            </Field>
            <Field label="Department key" hint="Optional">
              <Input
                value={expandForm.department_key}
                onChange={(event) =>
                  setExpandForm((current) => ({
                    ...current,
                    department_key: event.target.value,
                  }))
                }
                placeholder="research"
              />
            </Field>
          </div>
          <Field label="Accent color">
            <input
              type="color"
              value={expandForm.color}
              onChange={(event) =>
                setExpandForm((current) => ({ ...current, color: event.target.value }))
              }
              className="h-10 w-full cursor-pointer rounded-lg border border-white/10 bg-black/25 px-1"
            />
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => setExpandOpen(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              loading={expandMutation.isPending}
              disabled={expandForm.name.trim().length < 2}
            >
              <Expand className="size-4" />
              Build room
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
