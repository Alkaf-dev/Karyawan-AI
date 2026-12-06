"use client";

import { useEffect, useRef, useState } from "react";
import { Building2, ChevronLeft, ChevronRight, DoorOpen, LayoutGrid, Minus, Plus, RotateCcw } from "lucide-react";
import * as THREE from "three";

import {
  SEAT_HEIGHT,
  StaticBatch,
  carpetTexture,
  disposeMaterialCache,
  glassWall,
  hashString,
  makePerson,
  mat,
  mixColor,
  outerWall,
  parseColor,
  roomObject,
  staircase,
  stairwellRail,
  tileTexture,
  woodTexture,
  workstation,
  type PersonRig,
  type ScreenSlot,
} from "@/components/office/office-3d-models";
import { SkinnedFigure, loadCharacterModel } from "@/components/office/office-3d-skinned";
import {
  buildLayout,
  planRoute,
  stationInLayout,
  toLayout,
  toOriginalTile,
  type BuildingLayout,
  type FloorPoint,
  type Leg,
} from "@/lib/office-floors";
import { lookForCharacter } from "@/lib/office-character-looks";
import { CHARACTER_DRAG_TYPE, activityForState, characterFor, getCharacter, type CharacterActivity } from "@/lib/office-characters";

import { applyPose, targetPose, type Pose } from "./office-3d-poses";
import type { OfficeEmployee, OfficePlacement, OfficeSnapshot } from "@/lib/office-types";

const FLOOR_GAP = 3.1;
const WALK_SPEED = 1.7;
/** Ground speed of a rigged model's walk clip at normal playback, in office units per second. */
const MODEL_STRIDE_SPEED = 0.6;
/** Climbing is a little slower than walking on the flat. */
const CLIMB_SPEED = 1.25;
const CARD_ZOOM = 1.3;
const MODE_KEY = "karyawan-office-3d-mode";

const STATE_COLORS: Record<string, string> = {
  IDLE: "#94a3b8",
  THINKING: "#f59e0b",
  WORKING: "#10b981",
  RESEARCHING: "#3b82f6",
  WRITING: "#8b5cf6",
  DESIGNING: "#ec4899",
  VIDEO_EDITING: "#f97316",
  RECORDING: "#f97316",
  EDITING: "#0ea5e9",
  COLLABORATING: "#14b8a6",
  POSTING: "#22c55e",
  REVIEWING: "#eab308",
  DEVELOPING: "#06b6d4",
  IN_MEETING: "#a855f7",
  WAITING_APPROVAL: "#f59e0b",
  REPORTING: "#14b8a6",
  ERROR: "#ef4444",
  PAUSED: "#64748b",
};

const STATE_LABELS: Record<string, string> = {
  IDLE: "Siap menerima tugas",
  THINKING: "Sedang berpikir",
  WORKING: "Sedang bekerja",
  RESEARCHING: "Sedang riset",
  WRITING: "Menulis naskah",
  DESIGNING: "Mendesain",
  VIDEO_EDITING: "Mengedit video",
  RECORDING: "Merekam suara",
  EDITING: "Mengedit",
  COLLABORATING: "Berkolaborasi",
  POSTING: "Mengunggah konten",
  REVIEWING: "Memeriksa hasil",
  DEVELOPING: "Mengembangkan",
  IN_MEETING: "Sedang rapat",
  WAITING_APPROVAL: "Menunggu persetujuan",
  REPORTING: "Melapor ke CEO",
  ERROR: "Butuh bantuan",
  PAUSED: "Dijeda",
};

const STATE_EMOJI: Record<string, string> = {
  THINKING: "💭",
  WORKING: "💼",
  RESEARCHING: "🔎",
  WRITING: "✍️",
  DESIGNING: "🎨",
  VIDEO_EDITING: "🎬",
  RECORDING: "🎙️",
  EDITING: "✂️",
  COLLABORATING: "🤝",
  POSTING: "📣",
  REVIEWING: "👀",
  DEVELOPING: "💻",
  IN_MEETING: "💬",
  WAITING_APPROVAL: "⏳",
  REPORTING: "📋",
  ERROR: "⚠️",
};

type Callbacks = {
  onSelectEmployee: (id: string | null) => void;
  onSelectRoom: (id: string | null) => void;
  onFloorClick: (x: number, y: number) => void;
  onSelectPlacement?: (id: string | null) => void;
  /** A library character dropped on a room tile (backend coordinates, tile centre). */
  onDropCharacter?: (characterId: string, x: number, y: number, roomId: string) => void;
};

/** A placed library character: decoration that may mirror a linked employee's state. */
type PlacedView = {
  id: string;
  rig: PersonRig;
  chair: THREE.Group | null;
  floor: number;
  characterId: string;
  seated: boolean;
  activity: CharacterActivity;
  phase: number;
  pose: Pose | null;
};

type Props = Callbacks & {
  snapshot: OfficeSnapshot;
  selectedPlacementId?: string | null;
  selectedEmployeeId: string | null;
  selectedRoomId: string | null;
  /** Called when WebGL is unavailable so the page can fall back to the 2D view. */
  onUnsupported?: () => void;
};

type PersonView = {
  id: string;
  rig: PersonRig;
  floor: number;
  pos: { x: number; y: number };
  legs: Leg[];
  /** On the stairs between two floors, if any. */
  climb: Climb | null;
  /** Height above the floor the figure belongs to (on the stairs). */
  rise: number;
  target: { x: number; y: number } | null;
  state: string;
  workstationId: string | null;
  heading: number;
  phase: number;
  walk: number;
  card: HTMLDivElement;
  badge: HTMLDivElement;
  /** Library character the figure was built from; a change rebuilds the figure in place. */
  characterId: string;
  /** The character's rigged GLB once converted and loaded; the procedural figure stands in until then. */
  skinned: SkinnedFigure | null;
  /** Eased joint values of the procedural figure, blending between activity poses. */
  pose: Pose | null;
  /** Where the employee belongs: their chair, or the spot the backend sent them to. */
  home: FloorPoint | null;
  /** A walk to the CEO's desk to hand in a finished task's report, and back. Presentation only. */
  visit: ReportVisit | null;
};

/** A walk up or down the flight between two floors; the figure belongs to the lower floor meanwhile. */
type Climb = { from: number; to: number; t: number };

type ReportVisit = {
  phase: "going" | "there" | "back";
  spot: FloorPoint;
  /** Heading that faces the CEO while reporting. */
  face: number;
  /** Time (ms) to head back: a while after arriving, never past the backend's window. */
  leaveAt: number;
  /** Latest time (ms) the visit may last, from when the report state started. */
  deadline: number;
};

/** How long an employee stands at the CEO's desk reporting, and the backend's window for it. */
const REPORT_STAY_MS = 8_000;
const REPORT_WINDOW_MS = 90_000;

/** A rectangle minus an opening cut into it (or the whole rectangle), as up to four rectangles. */
function cutOut(x0: number, y0: number, x1: number, y1: number, hole: { x0: number; x1: number; y0: number; y1: number } | null) {
  if (!hole) return [{ x0, y0, x1, y1 }];
  const hx0 = Math.max(x0, hole.x0);
  const hx1 = Math.min(x1, hole.x1);
  const hy0 = Math.max(y0, hole.y0);
  const hy1 = Math.min(y1, hole.y1);
  return [
    { x0, y0, x1, y1: hy0 },
    { x0, y0: hy1, x1, y1 },
    { x0, y0: hy0, x1: hx0, y1: hy1 },
    { x0: hx1, y0: hy0, x1, y1: hy1 },
  ].filter((piece) => piece.x1 - piece.x0 > 0.001 && piece.y1 - piece.y0 > 0.001);
}

/**
 * "stack": every floor at once, lifted apart like a cut-away building; "detail": one whole floor;
 * "room": the camera close on one room, stepping room to room like a life-sim.
 */
export type ViewMode = "stack" | "detail" | "room";

export type RoomFocus = { id: string; name: string; color: string; floorName: string; people: number; index: number; total: number };

type Engine = {
  setSnapshot: (snapshot: OfficeSnapshot, structural: boolean) => void;
  setSelection: (employeeId: string | null, roomId: string | null) => void;
  setPlacementSelection: (placementId: string | null) => void;
  setFloor: (floor: number) => void;
  setMode: (mode: ViewMode) => void;
  stepRoom: (delta: number) => void;
  zoomBy: (factor: number) => void;
  reset: () => void;
  dispose: () => void;
};

function stationsToDraw(snapshot: OfficeSnapshot) {
  const assigned = new Set(snapshot.employees.map((employee) => employee.workstation_id).filter(Boolean) as string[]);
  const deskZones = new Set(["department", "office", "studio"]);
  const objectTiles = new Set<string>();
  for (const object of snapshot.objects) {
    for (let dx = 0; dx < object.width; dx += 1) {
      for (let dy = 0; dy < object.height; dy += 1) objectTiles.add(`${object.x + dx},${object.y + dy}`);
    }
  }
  const rooms = new Map(snapshot.rooms.map((room) => [room.id, room]));
  return snapshot.workstations.filter((station) => {
    if (assigned.has(station.id)) return true;
    const room = rooms.get(station.room_id);
    if (!room || !deskZones.has(room.zone_type)) return false;
    return !objectTiles.has(`${station.x},${station.y}`);
  });
}

function createEngine(
  host: HTMLDivElement,
  overlay: HTMLDivElement,
  callbacks: { current: Callbacks },
  initialMode: ViewMode,
  onView: (floor: number, mode: ViewMode, room: RoomFocus | null) => void,
): Engine {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.domElement.style.display = "block";
  renderer.domElement.style.touchAction = "none";
  renderer.domElement.setAttribute("aria-label", "AI Business City 3D office");
  host.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-10, 10, 10, -10, 0.1, 400);
  const offset = new THREE.Vector3(1, 1.05, 1).normalize().multiplyScalar(80);
  const target = new THREE.Vector3();
  const desiredTarget = new THREE.Vector3();
  const viewHeight = 16;

  scene.add(new THREE.HemisphereLight(0xffffff, 0xd9e1ea, 1.35));
  const sun = new THREE.DirectionalLight(0xfff4e6, 2.1);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.bias = -0.0006;
  sun.shadow.normalBias = 0.02;
  sun.shadow.radius = 4;
  scene.add(sun, sun.target);
  const fill = new THREE.DirectionalLight(0xe8f1ff, 0.55);
  fill.position.set(30, 25, 60);
  scene.add(fill);

  const floorGroups: THREE.Group[] = [];
  const peopleGroups: THREE.Group[] = [];
  let layout: BuildingLayout | null = null;
  let snapshot: OfficeSnapshot | null = null;
  let activeFloor = 1;
  let selectedEmployee: string | null = null;
  let selectedPlacement: string | null = null;
  const placed = new Map<string, PlacedView>();
  let selectedRoom: string | null = null;
  let hovered: string | null = null;
  let seats = new Map<string, { floor: number; x: number; y: number }>();
  let screens: { mesh: THREE.InstancedMesh; byStation: Map<string, number[]> }[] = [];
  let leds: THREE.InstancedMesh[] = [];
  let roomOutline: THREE.LineLoop | null = null;
  /** Room tags; world.y is relative to the room's floor, which moves when the view mode changes. */
  const roomLabels: { el: HTMLDivElement; floor: number; world: THREE.Vector3 }[] = [];
  const floorTags: { el: HTMLDivElement; floor: number; world: THREE.Vector3 }[] = [];
  const people = new Map<string, PersonView>();
  const timer = new THREE.Timer();
  let time = 0;
  let disposed = false;
  let frame = 0;

  let mode: ViewMode = initialMode;
  let focusRoomId: string | null = null;
  /** Current vertical distance between floors; eases towards desiredGap when the mode changes. */
  let gap = FLOOR_GAP;
  let desiredGap = FLOOR_GAP;
  let stackGap = FLOOR_GAP;
  /**
   * Floor surfaces (slab, corridor, room floors) of each floor that has a floor below. In the
   * building view the floors sit at their real height and these turn see-through, so the floor
   * below and the stairs between them show; desks, walls and people stay solid.
   */
  const seeThrough: THREE.MeshStandardMaterial[][] = [];
  let desiredZoom: number | null = null;
  const sunOffset = new THREE.Vector3(-14, 26, 10);

  const floorY = (level: number) => level * gap;

  // glass lift shafts linking the floors in the stacked view
  const shaftGroup = new THREE.Group();
  scene.add(shaftGroup);
  const shaftMaterial = new THREE.MeshStandardMaterial({ color: 0xa9c4dc, transparent: true, opacity: 0.22, roughness: 0.1, depthWrite: false });
  const shaftFrameMaterial = mat(0x8d969e, { roughness: 0.3, metalness: 0.6 });

  // ---------------------------------------------------------------- camera

  const resize = () => {
    const width = Math.max(host.clientWidth, 1);
    const height = Math.max(host.clientHeight, 1);
    renderer.setSize(width, height, false);
    renderer.domElement.style.width = `${width}px`;
    renderer.domElement.style.height = `${height}px`;
    const aspect = width / height;
    camera.left = (-viewHeight * aspect) / 2;
    camera.right = (viewHeight * aspect) / 2;
    camera.top = viewHeight / 2;
    camera.bottom = -viewHeight / 2;
    camera.updateProjectionMatrix();
  };

  const placeCamera = () => {
    camera.position.copy(target).add(offset);
    camera.lookAt(target);
    sun.position.copy(target).add(sunOffset);
    sun.target.position.copy(target);
  };

  const floorCorners = (level: number, floorGap: number) => {
    const plan = layout!.floors[level];
    const y = level * floorGap;
    return [
      [0, 0],
      [plan.width, 0],
      [0, plan.height],
      [plan.width, plan.height],
    ].flatMap(([x, z]) => [new THREE.Vector3(x, y, z), new THREE.Vector3(x, y + 2.3, z)]);
  };

  /** Zoom that fits `points` around `center`, measured with the camera at zoom 1. */
  const measureZoom = (points: THREE.Vector3[], center: THREE.Vector3) => {
    const saveTarget = target.clone();
    const saveZoom = camera.zoom;
    target.copy(center);
    camera.zoom = 1;
    placeCamera();
    camera.updateMatrixWorld();
    camera.updateProjectionMatrix();
    let maxX = 0;
    let maxY = 0;
    for (const point of points) {
      const p = point.clone().project(camera);
      maxX = Math.max(maxX, Math.abs(p.x));
      maxY = Math.max(maxY, Math.abs(p.y));
    }
    target.copy(saveTarget);
    camera.zoom = saveZoom;
    camera.updateProjectionMatrix();
    placeCamera();
    return 0.92 / Math.max(maxX, maxY, 0.01);
  };

  /** Zoom at which the current view fits; zoom limits are relative to it. */
  let baseZoom = 1;
  /** Zoom at which a single floor fits; name cards appear when zoomed in past it. */
  let detailZoom = 1;

  const fitView = (instant: boolean) => {
    if (!layout) return;
    const focused = mode === "room" && focusRoomId ? layout.rooms.get(focusRoomId) : undefined;
    if (focused) {
      const y = focused.floor * FLOOR_GAP;
      const points = [
        [focused.x, focused.y],
        [focused.x + focused.width, focused.y],
        [focused.x, focused.y + focused.height],
        [focused.x + focused.width, focused.y + focused.height],
      ].flatMap(([x, z]) => [new THREE.Vector3(x, y, z), new THREE.Vector3(x, y + 1.6, z)]);
      const center = new THREE.Box3().setFromPoints(points).getCenter(new THREE.Vector3());
      center.y = y;
      // a little tighter than a full fit: the room fills the view, its neighbours peek in at the edges
      const zoom = measureZoom(points, center) * 0.9;
      const single = floorCorners(focused.floor, FLOOR_GAP);
      detailZoom = measureZoom(single, new THREE.Box3().setFromPoints(single).getCenter(new THREE.Vector3()));
      baseZoom = zoom;
      desiredTarget.copy(center);
      desiredZoom = zoom;
      if (instant) {
        target.copy(center);
        camera.zoom = zoom;
        camera.updateProjectionMatrix();
        placeCamera();
      }
      return;
    }
    const levels = mode === "stack" ? layout.floors.map((_, level) => level) : [activeFloor];
    const floorGap = mode === "stack" ? stackGap : FLOOR_GAP;
    const points = levels.flatMap((level) => floorCorners(level, floorGap));
    const center = new THREE.Box3().setFromPoints(points).getCenter(new THREE.Vector3());
    if (mode !== "stack") center.y = activeFloor * floorGap;
    const zoom = measureZoom(points, center);
    const single = floorCorners(activeFloor, floorGap);
    detailZoom = mode !== "stack" ? zoom : measureZoom(single, new THREE.Box3().setFromPoints(single).getCenter(new THREE.Vector3()));
    baseZoom = zoom;
    desiredTarget.copy(center);
    desiredZoom = zoom;
    if (instant) {
      target.copy(center);
      camera.zoom = zoom;
      camera.updateProjectionMatrix();
      placeCamera();
    }
  };

  // ---------------------------------------------------------------- scene building

  const clearFloors = () => {
    for (const list of seeThrough) for (const material of list ?? []) material.dispose();
    seeThrough.length = 0;
    for (const group of floorGroups) {
      // people live in their own groups and survive a rebuild
      for (const peopleGroup of peopleGroups) if (peopleGroup?.parent === group) group.remove(peopleGroup);
      scene.remove(group);
      group.traverse((object) => {
        const mesh = object as THREE.Mesh;
        mesh.geometry?.dispose();
      });
    }
    floorGroups.length = 0;
    for (const label of roomLabels) label.el.remove();
    roomLabels.length = 0;
    for (const tag of floorTags) tag.el.remove();
    floorTags.length = 0;
    for (const shaft of [...shaftGroup.children]) {
      shaftGroup.remove(shaft);
      shaft.traverse((object) => (object as THREE.Mesh).geometry?.dispose());
    }
    screens = [];
    leds = [];
  };

  const buildFloors = (data: OfficeSnapshot) => {
    clearFloors();
    layout = buildLayout(data);
    const rooms = new Map(data.rooms.map((room) => [room.id, room]));
    const stations = stationsToDraw(data);
    seats = new Map();

    layout.floors.forEach((plan, level) => {
      const group = new THREE.Group();
      group.position.y = floorY(level);
      scene.add(group);
      floorGroups[level] = group;
      if (!peopleGroups[level]) {
        peopleGroups[level] = new THREE.Group();
      }
      group.add(peopleGroups[level]);

      // slab + corridor floor, with an opening over the stairs on a floor they arrive at
      const stairs = plan.stairs;
      const opening = plan.stairsDown ? { x0: stairs.x0 - 0.1, x1: stairs.x1 + 0.1, y0: stairs.y0, y1: stairs.y1 + 0.1 } : null;
      const slabMaterial = new THREE.MeshStandardMaterial({ color: 0xe4e2dd, roughness: 0.8 });
      const surfaces: THREE.MeshStandardMaterial[] = [slabMaterial];
      seeThrough[level] = plan.stairsDown ? surfaces : [];
      for (const piece of cutOut(-0.3, -0.3, plan.width + 0.3, plan.height + 0.3, opening)) {
        const slab = new THREE.Mesh(new THREE.BoxGeometry(piece.x1 - piece.x0, 0.3, piece.y1 - piece.y0), slabMaterial);
        slab.position.set((piece.x0 + piece.x1) / 2, -0.15, (piece.y0 + piece.y1) / 2);
        slab.receiveShadow = true;
        group.add(slab);
      }
      const corridorMaterial = new THREE.MeshStandardMaterial({ map: tileTexture(), roughness: 0.32, metalness: 0.02 });
      surfaces.push(corridorMaterial);
      for (const piece of cutOut(0, 0, plan.width, plan.height, opening)) {
        const geometry = new THREE.PlaneGeometry(piece.x1 - piece.x0, piece.y1 - piece.y0);
        // one tile per unit, continuous across the pieces
        const uv = geometry.attributes.uv;
        for (let i = 0; i < uv.count; i += 1) {
          uv.setXY(i, piece.x0 + uv.getX(i) * (piece.x1 - piece.x0), piece.y0 + uv.getY(i) * (piece.y1 - piece.y0));
        }
        const corridor = new THREE.Mesh(geometry, corridorMaterial);
        corridor.rotation.x = -Math.PI / 2;
        corridor.position.set((piece.x0 + piece.x1) / 2, 0.002, (piece.y0 + piece.y1) / 2);
        corridor.receiveShadow = true;
        group.add(corridor);
      }

      const batch = new StaticBatch();
      const ledPositions: THREE.Vector3[] = [];
      const slots: { stationId: string; slot: ScreenSlot }[] = [];

      for (const placed of plan.rooms) {
        const room = placed.room;
        const accent = parseColor(room.color, 0x5eead4);
        const wood = ["lobby", "lounge", "meeting", "office"].includes(room.zone_type);
        let material: THREE.MeshStandardMaterial;
        if (wood) {
          const texture = woodTexture().clone();
          texture.repeat.set(placed.width / 2, placed.height / 2);
          texture.needsUpdate = true;
          material = new THREE.MeshStandardMaterial({ map: texture, roughness: 0.42 });
        } else if (room.zone_type === "infrastructure") {
          material = new THREE.MeshStandardMaterial({ color: 0xcfd4da, roughness: 0.5 });
        } else {
          const texture = carpetTexture(mixColor(0xf1ebe0, accent, 0.08)).clone();
          texture.repeat.set(placed.width / 3, placed.height / 3);
          texture.needsUpdate = true;
          material = new THREE.MeshStandardMaterial({ map: texture, roughness: 0.95 });
        }
        surfaces.push(material);
        const roomFloor = new THREE.Mesh(new THREE.PlaneGeometry(placed.width, placed.height), material);
        roomFloor.rotation.x = -Math.PI / 2;
        roomFloor.position.set(placed.x + placed.width / 2, 0.006, placed.y + placed.height / 2);
        roomFloor.receiveShadow = true;
        group.add(roomFloor);
        // accent strip along the front edge
        batch.box(placed.width, 0.012, 0.08, mat(accent, { roughness: 0.6 }), placed.x + placed.width / 2, 0.006, placed.y + placed.height - 0.04, { shadow: false });

        const gaps = { n: new Set<number>(), s: new Set<number>(), w: new Set<number>(), e: new Set<number>() };
        for (const door of placed.doors) {
          if (door.y === placed.y) gaps.n.add(door.x - placed.x);
          if (door.y === placed.y + placed.height - 1) gaps.s.add(door.x - placed.x);
          if (door.x === placed.x) gaps.w.add(door.y - placed.y);
          if (door.x === placed.x + placed.width - 1) gaps.e.add(door.y - placed.y);
        }
        glassWall(batch, placed.x, placed.y, placed.x + placed.width, placed.y, gaps.n);
        glassWall(batch, placed.x, placed.y + placed.height, placed.x + placed.width, placed.y + placed.height, gaps.s);
        glassWall(batch, placed.x, placed.y, placed.x, placed.y + placed.height, gaps.w);
        glassWall(batch, placed.x + placed.width, placed.y, placed.x + placed.width, placed.y + placed.height, gaps.e);

        for (const object of data.objects.filter((item) => item.room_id === room.id)) {
          const ox = placed.x + (object.x - room.x);
          const oz = placed.y + (object.y - room.y);
          const coveredByDesk = stations.some(
            (station) =>
              station.room_id === room.id &&
              data.employees.some((employee) => employee.workstation_id === station.id) &&
              station.x >= object.x && station.x < object.x + object.width &&
              station.y >= object.y && station.y < object.y + object.height,
          );
          if (coveredByDesk && object.width * object.height === 1) continue;
          roomObject(batch, object, ox, oz, room, ledPositions);
        }

        // room name tag
        const el = document.createElement("div");
        el.className =
          "pointer-events-auto absolute left-0 top-0 flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-full border border-black/5 bg-white/90 px-2.5 py-1 text-[11px] font-semibold text-slate-700 shadow-md backdrop-blur transition hover:scale-105";
        el.innerHTML = `<span style="background:${room.color}" class="inline-block size-2 rounded-full"></span>${room.name}`;
        el.addEventListener("click", (event) => {
          event.stopPropagation();
          callbacks.current.onSelectRoom(room.id);
          callbacks.current.onSelectEmployee(null);
        });
        // above activity badges (no z-index), below name cards (10/20)
        el.style.zIndex = "5";
        overlay.appendChild(el);
        roomLabels.push({ el, floor: level, world: new THREE.Vector3(placed.x + placed.width / 2, 0.05, placed.y + placed.height + 0.45) });
      }

      for (const station of stations) {
        const point = stationInLayout(layout!, station);
        if (!point || point.floor !== level) continue;
        const room = rooms.get(station.room_id);
        const accent = parseColor(room?.color, 0x5eead4);
        const divider = room?.zone_type === "department";
        for (const slot of workstation(batch, point.x, point.y, hashString(station.key), accent, divider)) {
          slots.push({ stationId: station.id, slot });
        }
        seats.set(station.id, { floor: level, x: point.x + 0.5, y: point.y + 0.08 });
      }

      // outer walls on the two back sides; the stairs in the hall on the left
      outerWall(batch, 0, 0, plan.width, 0, new Set([1, 2]));
      outerWall(batch, 0, 0, 0, plan.height);
      // the flight rises away from the camera (foot at y1, top at y0); the opening is left open there
      if (plan.stairsUp) staircase(batch, stairs.x0, stairs.x1, stairs.y1, stairs.y0, FLOOR_GAP);
      if (plan.stairsDown) stairwellRail(batch, stairs.x0, stairs.x1, stairs.y0, stairs.y1, "z0");
      batch.build(group);

      // floor name tag at the left corner, shown in the stacked view
      const tag = document.createElement("div");
      tag.className =
        "pointer-events-auto absolute left-0 top-0 cursor-pointer whitespace-nowrap rounded-lg bg-slate-900/85 px-3 py-1.5 text-[12px] font-bold text-white shadow-lg backdrop-blur transition hover:bg-teal-600";
      tag.textContent = plan.name;
      tag.title = "Lihat lantai ini lebih rinci";
      tag.addEventListener("click", (event) => {
        event.stopPropagation();
        activeFloor = level;
        setMode("detail");
      });
      overlay.appendChild(tag);
      // the floors stack close, so their tags take different corners on the left side: the top
      // floor at the back, the floors below at the front
      const top = level === layout!.floors.length - 1;
      floorTags.push({ el: tag, floor: level, world: new THREE.Vector3(-0.6, 0, top ? 1.2 : plan.height - 0.6) });

      // stacked view: a glass stairwell from the top of the flight below up to this floor's opening
      if (plan.stairsDown) {
        const shaft = new THREE.Group();
        shaft.userData.level = level;
        const width = stairs.x1 - stairs.x0;
        const depth = stairs.y1 - stairs.y0;
        const glass = new THREE.Mesh(new THREE.BoxGeometry(width, 1, depth), shaftMaterial);
        glass.position.set(stairs.x0 + width / 2, 0.5, stairs.y0 + depth / 2);
        shaft.add(glass);
        for (const [x, z] of [
          [stairs.x0, stairs.y0],
          [stairs.x1, stairs.y0],
          [stairs.x0, stairs.y1],
          [stairs.x1, stairs.y1],
        ]) {
          const post = new THREE.Mesh(new THREE.BoxGeometry(0.05, 1, 0.05), shaftFrameMaterial);
          post.position.set(x, 0.5, z);
          shaft.add(post);
        }
        shaft.visible = false;
        shaftGroup.add(shaft);
      }

      // glowing screens as one instanced mesh per floor
      const screenMesh = new THREE.InstancedMesh(
        new THREE.PlaneGeometry(1, 1),
        new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false }),
        Math.max(slots.length, 1),
      );
      const byStation = new Map<string, number[]>();
      const matrix = new THREE.Matrix4();
      slots.forEach(({ stationId, slot }, index) => {
        matrix.compose(slot.position, new THREE.Quaternion().setFromEuler(new THREE.Euler(0, slot.ry, 0)), new THREE.Vector3(slot.width, slot.height, 1));
        screenMesh.setMatrixAt(index, matrix);
        screenMesh.setColorAt(index, new THREE.Color(0x1b2430));
        const list = byStation.get(stationId) ?? [];
        list.push(index);
        byStation.set(stationId, list);
      });
      screenMesh.count = slots.length;
      group.add(screenMesh);
      screens[level] = { mesh: screenMesh, byStation };

      if (ledPositions.length > 0) {
        const ledMesh = new THREE.InstancedMesh(
          new THREE.SphereGeometry(0.018, 6, 4),
          new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false }),
          ledPositions.length,
        );
        ledPositions.forEach((position, index) => {
          matrix.makeTranslation(position.x, position.y, position.z);
          ledMesh.setMatrixAt(index, matrix);
          ledMesh.setColorAt(index, new THREE.Color(0x34d399));
        });
        group.add(ledMesh);
        leds.push(ledMesh);
      }
    });

    // shadow camera covers the largest floor
    const span = Math.max(...layout.floors.map((plan) => Math.max(plan.width, plan.height))) * 0.85 + 4;
    sun.shadow.camera.left = -span;
    sun.shadow.camera.right = span;
    sun.shadow.camera.top = span;
    sun.shadow.camera.bottom = -span;
    sun.shadow.camera.near = 1;
    sun.shadow.camera.far = 120;
    sun.shadow.camera.updateProjectionMatrix();
    // the building view keeps the floors at their real height: the stairs join them directly
    stackGap = FLOOR_GAP;
    desiredGap = mode === "stack" ? stackGap : FLOOR_GAP;
    applyGap();
    applyFloorVisibility();
    updateRoomOutline();
  };

  const applyFloorVisibility = () => {
    const xray = mode === "stack";
    for (const list of seeThrough) {
      for (const material of list ?? []) {
        if (material.transparent === xray) continue;
        material.transparent = xray;
        material.opacity = xray ? 0.5 : 1;
        material.depthWrite = !xray;
        material.needsUpdate = true;
      }
    }
    floorGroups.forEach((group, level) => {
      group.visible = mode === "stack" || level <= activeFloor;
    });
    shaftGroup.visible = mode === "stack";
  };

  /** Move floors (and lift shafts) to the current gap. */
  const applyGap = () => {
    floorGroups.forEach((group, level) => {
      group.position.y = floorY(level);
    });
    for (const shaft of shaftGroup.children) {
      const level = shaft.userData.level as number;
      // from the top of the flight below (which rises FLOOR_GAP) to the underside of this floor
      const bottom = floorY(level - 1) + FLOOR_GAP;
      const height = floorY(level) - 0.3 - bottom;
      shaft.visible = height > 0.5;
      shaft.position.y = bottom;
      shaft.scale.y = Math.max(height, 0.01);
    }
  };

  const updateRoomOutline = () => {
    if (roomOutline) {
      roomOutline.parent?.remove(roomOutline);
      roomOutline.geometry.dispose();
      roomOutline = null;
    }
    if (!layout || !selectedRoom) return;
    const placed = layout.rooms.get(selectedRoom);
    if (!placed) return;
    const points = [
      new THREE.Vector3(placed.x, 0.03, placed.y),
      new THREE.Vector3(placed.x + placed.width, 0.03, placed.y),
      new THREE.Vector3(placed.x + placed.width, 0.03, placed.y + placed.height),
      new THREE.Vector3(placed.x, 0.03, placed.y + placed.height),
    ];
    roomOutline = new THREE.LineLoop(
      new THREE.BufferGeometry().setFromPoints(points),
      new THREE.LineBasicMaterial({ color: placed.room.color, linewidth: 2 }),
    );
    floorGroups[placed.floor]?.add(roomOutline);
  };

  // ---------------------------------------------------------------- people

  const makeCard = () => {
    const card = document.createElement("div");
    card.className =
      "pointer-events-none absolute left-0 top-0 min-w-[120px] max-w-[190px] rounded-xl border border-black/5 bg-white/95 px-2.5 py-1.5 text-left shadow-lg backdrop-blur";
    const badge = document.createElement("div");
    badge.className =
      "pointer-events-none absolute left-0 top-0 flex size-6 items-center justify-center rounded-full border border-black/5 bg-white/95 text-[12px] shadow-md";
    overlay.appendChild(card);
    overlay.appendChild(badge);
    return { card, badge };
  };

  const fillCard = (view: PersonView, employee: OfficeEmployee) => {
    const color = STATE_COLORS[view.state] ?? "#94a3b8";
    const activity = employee.current_task?.title || STATE_LABELS[view.state] || view.state;
    const name = employee.name.split(" ")[0] || employee.name;
    view.card.innerHTML = `
      <div class="flex items-center gap-1.5 text-[11px] font-bold text-slate-800">
        <span class="inline-block size-2 shrink-0 rounded-full" style="background:${color}"></span>
        <span class="truncate">${name.replace(/</g, "&lt;")}</span>
      </div>
      <div class="truncate text-[10px] text-slate-500">${activity.replace(/</g, "&lt;")}</div>`;
    view.badge.textContent = STATE_EMOJI[view.state] ?? "";
  };

  const isSeated = (view: PersonView) => {
    if (!view.workstationId || view.legs.length > 0 || view.climb) return false;
    const seat = seats.get(view.workstationId);
    if (!seat || seat.floor !== view.floor) return false;
    return Math.abs(seat.x - view.pos.x) < 0.35 && Math.abs(seat.y - view.pos.y) < 0.35;
  };

  const attach = (view: PersonView, floor: number) => {
    view.floor = floor;
    peopleGroups[floor]?.add(view.rig.root);
  };

  /**
   * The backend parks a working employee on the front half of their desk tile; in 3D the chair is
   * behind the desk (sitters face the camera), so any goal on one's own desk tile becomes the chair.
   */
  const toSeat = (workstationId: string | null, goal: FloorPoint): FloorPoint => {
    const seat = workstationId ? seats.get(workstationId) : undefined;
    if (!seat || seat.floor !== goal.floor) return goal;
    if (Math.floor(goal.x) !== Math.floor(seat.x) || Math.floor(goal.y) !== Math.floor(seat.y)) return goal;
    return { floor: seat.floor, x: seat.x, y: seat.y };
  };

  const buildFigure = (employeeId: string, character: ReturnType<typeof characterFor>) => {
    const rig = makePerson(lookForCharacter(character.id), { female: character.gender === "female", seed: hashString(employeeId), characterId: character.id });
    rig.hit.userData.employeeId = employeeId;
    return rig;
  };

  /** Swap the procedural stand-in for the character's GLB when the registry marks one ready. */
  const attachModel = (view: PersonView) => {
    view.skinned?.dispose();
    view.skinned = null;
    const character = getCharacter(view.characterId);
    const pending = character ? loadCharacterModel(character) : null;
    if (!character || !pending) return; // pending_conversion: keep the procedural figure
    const rig = view.rig;
    pending
      .then((gltf) => {
        if (disposed || view.rig !== rig || view.characterId !== character.id) return;
        const figure = new SkinnedFigure(gltf, character);
        rig.body.visible = false;
        rig.root.add(figure.object);
        view.skinned = figure;
      })
      .catch(() => {
        // a missing or broken GLB never breaks the office: keep the procedural figure
      });
  };

  /**
   * Where a reporter stands: the nearest free tile beside or in front of the CEO's desk (never on
   * furniture or another desk), one per reporter so they don't stand inside each other, inside the
   * CEO's room. Faces the CEO.
   */
  const reportSpot = (data: OfficeSnapshot, reporterId: string): { spot: FloorPoint; face: number } | null => {
    if (!layout) return null;
    const ceo = data.employees.find((item) => item.role_key === "ceo");
    if (!ceo || ceo.id === reporterId) return null;
    const seat = ceo.workstation_id ? seats.get(ceo.workstation_id) : undefined;
    const ceoAt = seat ?? (ceo.position ? toLayout(data, layout, ceo.position.x, ceo.position.y) : null);
    if (!ceoAt) return null;
    const room = ceo.room_id ? layout.rooms.get(ceo.room_id) : undefined;
    const tile = (x: number, y: number) => `${Math.floor(x)},${Math.floor(y)}`;
    const blocked = new Set<string>();
    for (const obj of data.objects) {
      for (let dx = 0; dx < obj.width; dx += 1) {
        for (let dy = 0; dy < obj.height; dy += 1) {
          const at = toLayout(data, layout, obj.x + dx + 0.5, obj.y + dy + 0.5);
          if (at.floor === ceoAt.floor) blocked.add(tile(at.x, at.y));
        }
      }
    }
    for (const station of data.workstations) {
      const at = toLayout(data, layout, station.x + 0.5, station.y + 0.5);
      if (at.floor === ceoAt.floor) blocked.add(tile(at.x, at.y));
    }
    for (const other of people.values()) {
      if (other.id !== reporterId && other.visit && other.visit.phase !== "back") blocked.add(tile(other.visit.spot.x, other.visit.spot.y));
    }
    const cx = Math.floor(ceoAt.x);
    const cy = Math.floor(ceoAt.y);
    let best: { x: number; y: number; score: number } | null = null;
    for (let dx = -2; dx <= 2; dx += 1) {
      for (let dy = -1; dy <= 2; dy += 1) {
        const x = cx + dx;
        const y = cy + dy;
        if (blocked.has(`${x},${y}`)) continue;
        // inside the room, off the wall tiles along its edge
        if (room && (x < room.x + 1 || y < room.y + 1 || x > room.x + room.width - 2 || y > room.y + room.height - 2)) continue;
        // close to the CEO, preferably in front (toward the camera) rather than behind the desk
        const score = Math.hypot(dx, dy) + (dy < 1 ? 0.8 : 0);
        if (!best || score < best.score) best = { x: x + 0.5, y: y + 0.5, score };
      }
    }
    if (!best) return null;
    return { spot: { floor: ceoAt.floor, x: best.x, y: best.y }, face: Math.atan2(ceoAt.x - best.x, ceoAt.y - best.y) };
  };

  /** Start, keep or end the walk to the CEO's desk from the employee's REPORTING state. */
  const syncVisit = (view: PersonView, employee: OfficeEmployee, data: OfficeSnapshot) => {
    if (!layout) return;
    const since = Date.parse(employee.state?.updated_at ?? "");
    const age = Number.isNaN(since) ? 0 : Math.max(0, Date.now() - since);
    const reporting = view.state === "REPORTING" && age < REPORT_WINDOW_MS;
    if (reporting && !view.visit) {
      const place = reportSpot(data, view.id);
      if (!place) return;
      const deadline = Date.now() + (REPORT_WINDOW_MS - age);
      view.visit = { phase: "going", spot: place.spot, face: place.face, leaveAt: deadline, deadline };
      view.legs = planRoute(layout, { floor: view.floor, x: view.pos.x, y: view.pos.y }, place.spot);
    } else if (!reporting && view.visit && view.visit.phase !== "back") {
      returnHome(view);
    }
  };

  const returnHome = (view: PersonView) => {
    if (!layout || !view.visit) return;
    view.visit.phase = "back";
    view.legs = view.home ? planRoute(layout, { floor: view.floor, x: view.pos.x, y: view.pos.y }, view.home) : [];
  };

  /** Per frame: arrive, report a while, then head back. */
  const stepVisit = (view: PersonView) => {
    const visit = view.visit;
    if (!visit) return;
    const arrived = view.legs.length === 0 && !view.climb;
    const now = Date.now();
    if (visit.phase === "going" && arrived) {
      visit.phase = "there";
      visit.leaveAt = Math.min(now + REPORT_STAY_MS, visit.deadline);
    } else if (visit.phase === "there" && now >= visit.leaveAt) {
      returnHome(view);
    } else if (visit.phase === "back" && arrived) {
      view.visit = null;
    }
  };

  const syncPeople = (data: OfficeSnapshot) => {
    if (!layout) return;
    const ids = new Set(data.employees.map((employee) => employee.id));
    for (const [id, view] of people) {
      if (!ids.has(id)) {
        view.rig.root.removeFromParent();
        view.skinned?.dispose();
        view.card.remove();
        view.badge.remove();
        people.delete(id);
      }
    }
    for (const employee of data.employees) {
      const position = employee.position;
      const here = toLayout(data, layout, position?.x ?? 0, position?.y ?? 0);
      let view = people.get(employee.id);
      const character = characterFor(employee);
      if (view && view.characterId !== character.id) {
        // the owner picked another character: swap the figure, keep position and route
        const parent = view.rig.root.parent;
        const rotation = view.rig.root.rotation.y;
        view.rig.root.removeFromParent();
        view.rig = buildFigure(employee.id, character);
        view.rig.root.rotation.y = rotation;
        parent?.add(view.rig.root);
        view.characterId = character.id;
        attachModel(view);
      }
      if (!view) {
        const rig = buildFigure(employee.id, character);
        const { card, badge } = makeCard();
        view = {
          id: employee.id,
          rig,
          floor: here.floor,
          pos: { x: here.x, y: here.y },
          legs: [],
          climb: null,
          rise: 0,
          target: null,
          state: "IDLE",
          workstationId: employee.workstation_id,
          heading: Math.PI,
          phase: Math.random() * Math.PI * 2,
          walk: 0,
          card,
          badge,
          characterId: character.id,
          skinned: null,
          pose: null,
          home: null,
          visit: null,
        };
        people.set(employee.id, view);
        attach(view, here.floor);
        attachModel(view);
      }
      const tx = position?.target_x ?? position?.x ?? 0;
      const ty = position?.target_y ?? position?.y ?? 0;
      if (!view.target || Math.abs(view.target.x - tx) > 0.01 || Math.abs(view.target.y - ty) > 0.01) {
        const first = view.target === null;
        view.target = { x: tx, y: ty };
        const goal: FloorPoint = toSeat(employee.workstation_id, toLayout(data, layout, tx, ty));
        view.home = goal;
        if (first && !position?.is_moving) {
          attach(view, goal.floor);
          view.pos = { x: goal.x, y: goal.y };
          view.legs = [];
        } else if (!view.visit) {
          view.legs = planRoute(layout, { floor: view.floor, x: view.pos.x, y: view.pos.y }, goal);
        }
      }
      view.workstationId = employee.workstation_id;
      view.state = employee.state?.state || "IDLE";
      syncVisit(view, employee, data);
      fillCard(view, employee);
    }
    paintScreens();
  };

  const paintScreens = () => {
    const busy = new Map<string, number>();
    for (const view of people.values()) {
      if (!view.workstationId || !isSeated(view)) continue;
      const color = view.state === "IDLE" || view.state === "PAUSED" ? "#9fc9e8" : STATE_COLORS[view.state] ?? "#5eead4";
      busy.set(view.workstationId, new THREE.Color(color).getHex());
    }
    const color = new THREE.Color();
    for (const floor of screens) {
      if (!floor) continue;
      for (const [stationId, indices] of floor.byStation) {
        const glow = busy.get(stationId);
        for (const index of indices) {
          if (glow === undefined) color.setHex(0x1b2430);
          else color.setHex(glow).lerp(new THREE.Color(0xffffff), 0.25 + 0.12 * Math.sin(time * 3 + index));
          floor.mesh.setColorAt(index, color);
        }
      }
      if (floor.mesh.instanceColor) floor.mesh.instanceColor.needsUpdate = true;
    }
  };

  // ---------------------------------------------------------------- placed library characters

  /** A plain office chair for a placed character that sits; it turns with the figure. */
  const chairFor = () => {
    const group = new THREE.Group();
    const frame = mat(0x2b2e33);
    const seat = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.05, 0.32), frame);
    seat.position.set(0, SEAT_HEIGHT - 0.03, -0.02);
    const back = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.34, 0.05), frame);
    back.position.set(0, SEAT_HEIGHT + 0.16, -0.17);
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.022, SEAT_HEIGHT - 0.05, 8), mat(0x8a8f99));
    post.position.set(0, (SEAT_HEIGHT - 0.05) / 2, -0.02);
    const foot = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.16, 0.025, 14), mat(0x3a3e45));
    foot.position.set(0, 0.012, -0.02);
    for (const mesh of [seat, back, post, foot]) {
      mesh.castShadow = true;
      group.add(mesh);
    }
    return group;
  };

  const removePlaced = (view: PlacedView) => {
    view.rig.root.removeFromParent();
    view.chair?.traverse((object) => (object as THREE.Mesh).geometry?.dispose());
  };

  const placedActivity = (placement: OfficePlacement, data: OfficeSnapshot, seated: boolean): CharacterActivity => {
    if (placement.activity !== "auto") return placement.activity as CharacterActivity;
    const employee = placement.employee_id ? data.employees.find((item) => item.id === placement.employee_id) : undefined;
    const raw = employee?.state?.state ?? placement.employee_state ?? "IDLE";
    // a placed figure stays where it was put: the report walk belongs to the employee's own figure
    const state = raw === "REPORTING" ? "IDLE" : raw;
    return activityForState(state, { seated, moving: false });
  };

  const syncPlacements = (data: OfficeSnapshot) => {
    if (!layout) return;
    const list = data.placements ?? [];
    const ids = new Set(list.map((item) => item.id));
    for (const [id, view] of placed) {
      if (!ids.has(id)) {
        removePlaced(view);
        placed.delete(id);
      }
    }
    for (const placement of list) {
      const character = getCharacter(placement.character_id);
      if (!character) continue;
      const seated = placement.posture === "sitting";
      let view = placed.get(placement.id);
      if (view && (view.characterId !== character.id || view.seated !== seated)) {
        removePlaced(view);
        view = undefined;
      }
      if (!view) {
        const rig = makePerson(lookForCharacter(character.id), {
          female: character.gender === "female",
          seed: hashString(placement.id),
          characterId: character.id,
        });
        rig.hit.userData.placementId = placement.id;
        const chair = seated ? chairFor() : null;
        if (chair) rig.root.add(chair);
        for (const prop of rig.props) prop.visible = !seated;
        if (rig.skirt) rig.skirt.rotation.x = seated ? -1.35 : 0;
        // facing the camera, like everyone standing still in the office
        rig.root.rotation.y = Math.PI / 4;
        view = { id: placement.id, rig, chair, floor: 0, characterId: character.id, seated, activity: "idle", phase: Math.random() * Math.PI * 2, pose: null };
        placed.set(placement.id, view);
      }
      const here = toLayout(data, layout, placement.x, placement.y);
      view.floor = here.floor;
      peopleGroups[here.floor]?.add(view.rig.root);
      view.rig.root.position.set(here.x, 0, here.y);
      view.activity = placedActivity(placement, data, seated);
    }
  };

  const animatePlaced = (view: PlacedView, dt: number) => {
    const rig = view.rig;
    const target = targetPose({
      activity: view.activity,
      seated: view.seated,
      t: time + view.phase,
      walk: 0,
      holding: rig.holding,
      carryLeft: rig.carryLeft,
    });
    view.pose = applyPose(rig, target, view.pose, dt, 8);
    rig.ring.visible = view.id === selectedPlacement;
  };

  // ---------------------------------------------------------------- stairs

  /** Head for the next floor: one flight, up or down. The figure joins the lower floor meanwhile. */
  const startClimb = (view: PersonView, floor: number) => {
    const from = view.floor;
    const to = from + Math.sign(floor - from);
    attach(view, Math.min(from, to));
    view.climb = { from, to, t: 0 };
  };

  /**
   * Move along the flight: on the flat from the foot to the first step, up the steps, then onto
   * the landing at the top (or the reverse going down). In the stacked view the floors are pulled
   * apart, so stepping off the top moves the figure across the gap to the floor above.
   */
  const stepClimb = (view: PersonView, dt: number) => {
    const climb = view.climb!;
    const up = climb.to > climb.from;
    const stairs = layout!.floors[Math.min(climb.from, climb.to)].stairs;
    const length = Math.abs(stairs.foot.y - stairs.top.y);
    climb.t = Math.min(1, climb.t + (CLIMB_SPEED * dt) / length);
    const along = up ? climb.t : 1 - climb.t;
    // the flight rises from the foot (front, y1) toward the top (back, y0)
    const y = stairs.foot.y + (stairs.top.y - stairs.foot.y) * along;
    const onSteps = Math.min(1, Math.max(0, (stairs.y1 - y) / (stairs.y1 - stairs.y0)));
    view.pos = { x: stairs.foot.x, y };
    view.rise = onSteps * FLOOR_GAP;
    view.heading = up ? Math.PI : 0;
    if (climb.t < 1) return;
    view.climb = null;
    view.rise = 0;
    attach(view, climb.to);
    view.pos = up ? { ...stairs.top } : { ...stairs.foot };
  };

  const animatePerson = (view: PersonView, dt: number) => {
    const rig = view.rig;
    let moving = false;
    stepVisit(view);
    if (view.climb) {
      moving = true;
      stepClimb(view, dt);
    } else if (view.legs.length > 0) {
      const leg = view.legs[0];
      if (leg.floor !== view.floor) {
        startClimb(view, leg.floor);
      } else if (leg.path.length === 0) {
        view.legs.shift();
        if (view.legs.length > 0 && view.legs[0].floor !== view.floor) startClimb(view, view.legs[0].floor);
      } else {
        moving = true;
        let remaining = WALK_SPEED * dt;
        while (remaining > 0 && leg.path.length > 0) {
          const next = leg.path[0];
          const dx = next.x - view.pos.x;
          const dy = next.y - view.pos.y;
          const distance = Math.hypot(dx, dy);
          if (distance > 0.001) view.heading = Math.atan2(dx, dy);
          if (distance <= remaining) {
            view.pos = { x: next.x, y: next.y };
            leg.path.shift();
            remaining -= distance;
          } else {
            view.pos = { x: view.pos.x + (dx / distance) * remaining, y: view.pos.y + (dy / distance) * remaining };
            remaining = 0;
          }
        }
        if (leg.path.length === 0) {
          view.legs.shift();
          if (view.legs.length > 0 && view.legs[0].floor !== view.floor) startClimb(view, view.legs[0].floor);
        }
      }
    }

    const seated = isSeated(view);
    const t = time + view.phase;
    rig.root.position.set(view.pos.x, view.rise, view.pos.y);
    let heading = view.heading;
    const reportingNow = view.visit?.phase === "there";
    if (seated) heading = 0; // desks face the camera
    else if (reportingNow) heading = view.visit!.face; // facing the CEO while handing in the report
    else if (!moving) heading = Math.PI / 4; // standing still: turn toward the camera to show the outfit
    // the report pose only at the CEO's desk; on the way and back at the desk it reads as idle
    const shownState = view.state === "REPORTING" && !reportingNow ? "IDLE" : view.state;
    // smooth turn
    const current = rig.root.rotation.y;
    let delta = heading - current;
    while (delta > Math.PI) delta -= Math.PI * 2;
    while (delta < -Math.PI) delta += Math.PI * 2;
    rig.root.rotation.y = current + delta * Math.min(1, dt * 10);

    if (view.skinned) {
      const figure = view.skinned;
      figure.setActivity(activityForState(shownState, { seated, moving }));
      figure.setWalkRate(WALK_SPEED / MODEL_STRIDE_SPEED);
      // sit on the chair: lift the clip's hips to the seat
      figure.object.position.y = seated ? SEAT_HEIGHT + 0.04 - figure.sitHipHeight : 0;
      if (seated) rig.root.position.z = view.pos.y + 0.02;
      figure.update(dt);
      rig.ring.visible = view.id === selectedEmployee;
      return;
    }

    for (const prop of rig.props) prop.visible = !seated;
    if (rig.skirt) rig.skirt.rotation.x = seated ? -1.35 : 0;
    if (seated) rig.root.position.z = view.pos.y + 0.02;
    if (moving) view.walk += dt * 9;
    const activity = activityForState(shownState, { seated, moving });
    const target = targetPose({ activity, seated, t, walk: view.walk, holding: rig.holding, carryLeft: rig.carryLeft, thinking: view.state === "THINKING" });
    // a fast follow while walking keeps the stride crisp; other activities blend softly
    view.pose = applyPose(rig, target, view.pose, dt, moving ? 24 : 8);
    rig.ring.visible = view.id === selectedEmployee;
  };

  // ---------------------------------------------------------------- overlay

  const projected = new THREE.Vector3();
  const updateOverlay = () => {
    const width = host.clientWidth;
    const height = host.clientHeight;
    const toScreen = (world: THREE.Vector3) => {
      projected.copy(world).project(camera);
      return { x: (projected.x * 0.5 + 0.5) * width, y: (-projected.y * 0.5 + 0.5) * height, inside: Math.abs(projected.x) < 1.1 && Math.abs(projected.y) < 1.1 };
    };
    const shown = (floor: number) => mode === "stack" || floor === activeFloor;
    const at = new THREE.Vector3();
    // in the building view the floors sit close; a covered floor's room names would clash with
    // the names on the floor above, so only the top floor names its rooms there
    const topFloor = (layout?.floors.length ?? 1) - 1;
    for (const label of roomLabels) {
      const visible = shown(label.floor) && (mode !== "stack" || label.floor === topFloor);
      const p = toScreen(at.copy(label.world).setY(label.world.y + floorY(label.floor)));
      label.el.style.display = visible && p.inside ? "flex" : "none";
      if (visible) label.el.style.transform = `translate(-50%, -50%) translate(${p.x}px, ${p.y}px)`;
    }
    for (const tag of floorTags) {
      const visible = mode === "stack";
      const p = toScreen(at.copy(tag.world).setY(floorY(tag.floor)));
      tag.el.style.display = visible && p.inside ? "block" : "none";
      if (visible) tag.el.style.transform = `translate(-100%, -50%) translate(${p.x}px, ${p.y}px)`;
    }
    const showCards = camera.zoom >= detailZoom * CARD_ZOOM;
    const focusedRoom = mode === "room" && focusRoomId ? layout?.rooms.get(focusRoomId) : undefined;
    const head = new THREE.Vector3();
    for (const view of people.values()) {
      const onFloor = shown(view.floor) && view.rig.root.visible;
      const seated = isSeated(view);
      head.set(view.pos.x, floorY(view.floor) + view.rise + (seated ? 1.42 : 1.55), view.pos.y);
      const p = toScreen(head);
      const focus = view.id === selectedEmployee || view.id === hovered;
      // zoomed in, everyone wears a "name · activity" bubble, like a life-sim game; in the room view
      // only the focused room's people do, neighbours keep the small activity badge
      const inRoom =
        !focusedRoom ||
        (view.floor === focusedRoom.floor &&
          view.pos.x >= focusedRoom.x && view.pos.x <= focusedRoom.x + focusedRoom.width &&
          view.pos.y >= focusedRoom.y && view.pos.y <= focusedRoom.y + focusedRoom.height);
      const wantsCard = onFloor && p.inside && (focus || (showCards && inRoom));
      const wantsBadge = onFloor && p.inside && !wantsCard && Boolean(STATE_EMOJI[view.state]);
      view.card.style.display = wantsCard ? "block" : "none";
      view.badge.style.display = wantsBadge ? "flex" : "none";
      const bob = Math.sin(time * 2 + view.phase) * 2;
      if (wantsCard) {
        view.card.style.transform = `translate(-50%, -100%) translate(${p.x}px, ${p.y + bob}px)`;
        view.card.style.zIndex = focus ? "20" : "10";
        view.card.style.outline = view.id === selectedEmployee ? "2px solid #14b8a6" : "none";
      }
      if (wantsBadge) view.badge.style.transform = `translate(-50%, -100%) translate(${p.x}px, ${p.y + bob}px)`;
    }
  };

  // ---------------------------------------------------------------- input

  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  const setPointer = (event: PointerEvent | MouseEvent) => {
    const rect = renderer.domElement.getBoundingClientRect();
    pointer.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
    raycaster.setFromCamera(pointer, camera);
  };
  const pickPerson = () => {
    const hits = raycaster.intersectObjects(
      [...people.values()]
        .filter((view) => (mode === "stack" || view.floor === activeFloor) && view.rig.root.visible)
        .map((view) => view.rig.hit),
      false,
    );
    return (hits[0]?.object.userData.employeeId as string | undefined) ?? null;
  };

  const pickPlacement = () => {
    const hits = raycaster.intersectObjects(
      [...placed.values()]
        .filter((view) => (mode === "stack" || view.floor === activeFloor) && view.rig.root.visible)
        .map((view) => view.rig.hit),
      false,
    );
    return (hits[0]?.object.userData.placementId as string | undefined) ?? null;
  };

  /** The backend room tile under the pointer (topmost floor whose slab it lands on), or null. */
  const pickTile = () => {
    if (!layout) return null;
    const levels = mode === "stack" ? layout.floors.map((_, level) => level).reverse() : [activeFloor];
    const hit = new THREE.Vector3();
    for (const level of levels) {
      const plan = layout.floors[level];
      const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -floorY(level));
      if (!raycaster.ray.intersectPlane(plane, hit)) continue;
      if (hit.x < 0 || hit.z < 0 || hit.x > plan.width || hit.z > plan.height) continue;
      return toOriginalTile(layout, level, Math.floor(hit.x), Math.floor(hit.z));
    }
    return null;
  };

  // library characters dragged in from the Character Library panel
  const onDragOver = (event: DragEvent) => {
    if (!event.dataTransfer?.types.includes(CHARACTER_DRAG_TYPE)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  };
  const onDrop = (event: DragEvent) => {
    const characterId = event.dataTransfer?.getData(CHARACTER_DRAG_TYPE);
    if (!characterId) return;
    event.preventDefault();
    setPointer(event);
    const tile = pickTile();
    if (tile) callbacks.current.onDropCharacter?.(characterId, tile.x + 0.5, tile.y + 0.5, tile.roomId);
  };
  host.addEventListener("dragover", onDragOver);
  host.addEventListener("drop", onDrop);

  let dragging = false;
  let dragDistance = 0;
  let last = { x: 0, y: 0 };
  const canvas = renderer.domElement;

  const onPointerDown = (event: PointerEvent) => {
    if (event.button !== 0) return;
    dragging = true;
    dragDistance = 0;
    last = { x: event.clientX, y: event.clientY };
    canvas.setPointerCapture(event.pointerId);
  };
  const onPointerMove = (event: PointerEvent) => {
    if (dragging) {
      const dx = event.clientX - last.x;
      const dy = event.clientY - last.y;
      last = { x: event.clientX, y: event.clientY };
      dragDistance += Math.hypot(dx, dy);
      if (dragDistance > 4) {
        const worldPerPixel = (camera.top - camera.bottom) / camera.zoom / Math.max(host.clientHeight, 1);
        const right = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0).setY(0).normalize();
        const up = new THREE.Vector3(-1, 0, -1).normalize();
        const pitch = Math.asin(offset.clone().normalize().y);
        target.addScaledVector(right, -dx * worldPerPixel);
        target.addScaledVector(up, (dy * worldPerPixel) / Math.sin(pitch));
        desiredTarget.copy(target);
        placeCamera();
      }
      return;
    }
    setPointer(event);
    const id = pickPerson() ?? pickPlacement();
    if (id !== hovered) {
      hovered = id;
      canvas.style.cursor = id ? "pointer" : "grab";
    }
  };
  const onPointerUp = (event: PointerEvent) => {
    if (!dragging) return;
    dragging = false;
    if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
    if (dragDistance > 5 || !layout) return;
    setPointer(event);
    const placement = pickPlacement();
    if (placement) {
      selectedPlacement = placement;
      callbacks.current.onSelectPlacement?.(placement);
      return;
    }
    const person = pickPerson();
    if (person) {
      const view = people.get(person);
      const employee = snapshot?.employees.find((item) => item.id === person);
      callbacks.current.onSelectEmployee(person);
      callbacks.current.onSelectRoom(employee?.room_id ?? null);
      if (view) selectedEmployee = person;
      return;
    }
    // topmost floor whose slab the click lands on
    const levels = mode === "stack" ? layout.floors.map((_, level) => level).reverse() : [activeFloor];
    const hit = new THREE.Vector3();
    for (const level of levels) {
      const plan = layout.floors[level];
      const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -floorY(level));
      if (!raycaster.ray.intersectPlane(plane, hit)) continue;
      if (hit.x < 0 || hit.z < 0 || hit.x > plan.width || hit.z > plan.height) continue;
      const original = toOriginalTile(layout, level, Math.floor(hit.x), Math.floor(hit.z));
      if (original) {
        callbacks.current.onFloorClick(original.x, original.y);
        return;
      }
      break;
    }
    callbacks.current.onSelectRoom(null);
  };
  const zoomBy = (factor: number) => {
    const max = baseZoom * (mode === "stack" ? 14 : mode === "room" ? 4 : 9);
    desiredZoom = Math.max(baseZoom * 0.6, Math.min(max, (desiredZoom ?? camera.zoom) * factor));
  };
  const onWheel = (event: WheelEvent) => {
    event.preventDefault();
    zoomBy(event.deltaY < 0 ? 1.12 : 1 / 1.12);
  };
  const onKey = (event: KeyboardEvent) => {
    const element = event.target as HTMLElement | null;
    if (element && (element.tagName === "INPUT" || element.tagName === "TEXTAREA" || element.tagName === "SELECT" || element.isContentEditable)) return;
    if (event.key === "Escape") {
      callbacks.current.onSelectEmployee(null);
      callbacks.current.onSelectRoom(null);
    } else if (event.key === "+" || event.key === "=") zoomBy(1.15);
    else if (event.key === "-" || event.key === "_") zoomBy(1 / 1.15);
    else if (event.key === "PageUp") setFloor(Math.min(activeFloor + 1, (layout?.floors.length ?? 1) - 1));
    else if (event.key === "PageDown") setFloor(Math.max(activeFloor - 1, 0));
    else if (event.key === "g" || event.key === "G") setMode(mode === "stack" ? "detail" : mode === "detail" ? "room" : "stack");
    else if (mode === "room" && event.key === "ArrowRight") stepRoom(1);
    else if (mode === "room" && event.key === "ArrowLeft") stepRoom(-1);
  };
  canvas.addEventListener("pointerdown", onPointerDown);
  canvas.addEventListener("pointermove", onPointerMove);
  canvas.addEventListener("pointerup", onPointerUp);
  canvas.addEventListener("pointercancel", onPointerUp);
  canvas.addEventListener("wheel", onWheel, { passive: false });
  window.addEventListener("keydown", onKey);
  canvas.style.cursor = "grab";

  const observer = new ResizeObserver(() => {
    resize();
  });
  observer.observe(host);
  resize();

  // ---------------------------------------------------------------- loop

  let screenTick = 0;
  let ledTick = 0;
  const loop = () => {
    if (disposed) return;
    frame = requestAnimationFrame(loop);
    timer.update();
    const dt = Math.min(timer.getDelta(), 0.1);
    time += dt;
    target.lerp(desiredTarget, Math.min(1, dt * 6));
    if (desiredZoom !== null && Math.abs(camera.zoom - desiredZoom) > 1e-4) {
      camera.zoom += (desiredZoom - camera.zoom) * Math.min(1, dt * 8);
      camera.updateProjectionMatrix();
    }
    if (gap !== desiredGap) {
      gap += (desiredGap - gap) * Math.min(1, dt * 5);
      if (Math.abs(desiredGap - gap) < 0.01) gap = desiredGap;
      applyGap();
    }
    placeCamera();
    for (const view of people.values()) animatePerson(view, dt);
    for (const view of placed.values()) animatePlaced(view, dt);
    screenTick += dt;
    if (screenTick > 0.25) {
      screenTick = 0;
      paintScreens();
    }
    ledTick += dt;
    if (ledTick > 0.3) {
      ledTick = 0;
      const color = new THREE.Color();
      for (const mesh of leds) {
        for (let i = 0; i < mesh.count; i += 1) {
          const on = Math.sin(time * (2 + (i % 5)) + i * 1.7) > -0.2;
          color.setHex(on ? (i % 3 === 2 ? 0xfbbf24 : 0x34d399) : 0x14532d);
          mesh.setColorAt(i, color);
        }
        if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
      }
    }
    renderScene();
    updateOverlay();
  };

  /**
   * With floors pulled apart, one shadow map cannot serve them all (the upper slab would shade the
   * floor below), so each floor is drawn in its own pass with the sun centred on it.
   */
  const renderScene = () => {
    const levels = floorGroups.map((group, level) => (group.visible ? level : -1)).filter((level) => level >= 0);
    if (!layout || gap <= FLOOR_GAP + 0.3 || levels.length < 2) {
      renderer.render(scene, camera);
      return;
    }
    renderer.autoClear = false;
    renderer.clear();
    const shaftsShown = shaftGroup.visible;
    levels.forEach((level, index) => {
      floorGroups.forEach((group, other) => {
        group.visible = other === level;
      });
      shaftGroup.visible = shaftsShown && index === 0;
      const plan = layout!.floors[level];
      sun.target.position.set(plan.width / 2, floorY(level), plan.height / 2);
      sun.position.copy(sun.target.position).add(sunOffset);
      renderer.render(scene, camera);
    });
    for (const level of levels) floorGroups[level].visible = true;
    shaftGroup.visible = shaftsShown;
    renderer.autoClear = true;
  };

  // ---------------------------------------------------------------- rooms

  /** Rooms in browsing order: departments upstairs first, then the common floor. */
  const roomOrder = () => (layout ? [...layout.floors].reverse().flatMap((plan) => plan.rooms) : []);

  const roomPeople = (roomId: string) => snapshot?.employees.filter((employee) => employee.room_id === roomId).length ?? 0;

  /** The busiest room (optionally on one floor): where the camera starts. */
  const busiestRoom = (floor?: number) => {
    let best: string | null = null;
    let most = -1;
    for (const placed of roomOrder()) {
      if (floor !== undefined && placed.floor !== floor) continue;
      const count = roomPeople(placed.room.id);
      if (count > most) {
        most = count;
        best = placed.room.id;
      }
    }
    return best;
  };

  const notify = () => {
    let room: RoomFocus | null = null;
    const order = roomOrder();
    const placed = mode === "room" && focusRoomId ? layout?.rooms.get(focusRoomId) : undefined;
    if (placed && layout) {
      room = {
        id: placed.room.id,
        name: placed.room.name,
        color: placed.room.color,
        floorName: layout.floors[placed.floor]?.name ?? "",
        people: roomPeople(placed.room.id),
        index: order.indexOf(placed),
        total: order.length,
      };
    }
    onView(activeFloor, mode, room);
  };

  const focusRoom = (roomId: string) => {
    const placed = layout?.rooms.get(roomId);
    if (!placed) return;
    focusRoomId = roomId;
    mode = "room";
    desiredGap = FLOOR_GAP;
    activeFloor = placed.floor;
    applyFloorVisibility();
    fitView(false);
    notify();
  };

  function stepRoom(delta: number) {
    const order = roomOrder();
    if (order.length === 0) return;
    const index = order.findIndex((placed) => placed.room.id === focusRoomId);
    const next = order[(((index < 0 ? 0 : index) + delta) % order.length + order.length) % order.length];
    focusRoom(next.room.id);
  }

  const setFloor = (floor: number) => {
    if (!layout || !layout.floors[floor]) return;
    if (mode === "stack") {
      activeFloor = floor;
      setMode("detail");
      return;
    }
    if (mode === "room") {
      const placed = focusRoomId ? layout.rooms.get(focusRoomId) : undefined;
      if (placed?.floor === floor) return;
      const roomId = busiestRoom(floor);
      if (roomId) focusRoom(roomId);
      return;
    }
    if (floor === activeFloor) return;
    activeFloor = floor;
    applyFloorVisibility();
    fitView(false);
    notify();
  };

  function setMode(next: ViewMode) {
    if (!layout) {
      mode = next;
      return;
    }
    if (next === "room") {
      const current = focusRoomId ? layout.rooms.get(focusRoomId) : undefined;
      const roomId = current ? current.room.id : busiestRoom(activeFloor) ?? busiestRoom();
      if (roomId) {
        focusRoom(roomId);
        return;
      }
      next = "detail";
    }
    mode = next;
    desiredGap = mode === "stack" ? stackGap : FLOOR_GAP;
    applyFloorVisibility();
    fitView(false);
    notify();
  }

  return {
    setSnapshot(data, structural) {
      snapshot = data;
      if (structural || !layout) {
        const firstBuild = !layout;
        buildFloors(data);
        if (!firstBuild && focusRoomId && !layout!.rooms.has(focusRoomId)) {
          // the focused room was removed: fall back to the busiest one
          focusRoomId = busiestRoom();
          if (mode === "room" && focusRoomId) focusRoom(focusRoomId);
        }
        if (firstBuild) {
          const counts = layout!.floors.map((_, level) =>
            data.employees.filter((employee) => toLayout(data, layout!, employee.position?.x ?? 0, employee.position?.y ?? 0).floor === level).length,
          );
          activeFloor = counts[1] >= counts[0] ? 1 : 0;
          if (mode === "room") {
            focusRoomId = busiestRoom(activeFloor) ?? busiestRoom();
            if (!focusRoomId) mode = "detail";
          }
          gap = desiredGap;
          applyGap();
          applyFloorVisibility();
          fitView(true);
          notify();
          if (!frame) loop();
        }
      }
      syncPeople(data);
      syncPlacements(data);
    },
    setPlacementSelection(placementId) {
      selectedPlacement = placementId;
      const view = placementId ? placed.get(placementId) : undefined;
      if (view && mode !== "stack" && view.floor !== activeFloor) setFloor(view.floor);
    },
    setSelection(employeeId, roomId) {
      selectedEmployee = employeeId;
      selectedRoom = roomId;
      updateRoomOutline();
      if (!layout) return;
      if (mode === "stack") return;
      if (mode === "room" && roomId && roomId !== focusRoomId && layout.rooms.has(roomId)) {
        focusRoom(roomId);
        return;
      }
      const view = employeeId ? people.get(employeeId) : undefined;
      if (view && view.floor !== activeFloor) setFloor(view.floor);
      else if (!view && roomId) {
        const placed = layout.rooms.get(roomId);
        if (placed && placed.floor !== activeFloor) setFloor(placed.floor);
      }
    },
    setFloor,
    setMode(next) {
      if (next !== mode) setMode(next);
    },
    stepRoom,
    zoomBy,
    reset() {
      fitView(false);
    },
    dispose() {
      disposed = true;
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("keydown", onKey);
      canvas.removeEventListener("pointerdown", onPointerDown);
      canvas.removeEventListener("pointermove", onPointerMove);
      canvas.removeEventListener("pointerup", onPointerUp);
      canvas.removeEventListener("pointercancel", onPointerUp);
      canvas.removeEventListener("wheel", onWheel);
      host.removeEventListener("dragover", onDragOver);
      host.removeEventListener("drop", onDrop);
      for (const view of people.values()) {
        view.skinned?.dispose();
        view.card.remove();
        view.badge.remove();
      }
      for (const view of placed.values()) removePlaced(view);
      placed.clear();
      for (const label of roomLabels) label.el.remove();
      for (const tag of floorTags) tag.el.remove();
      shaftMaterial.dispose();
      scene.traverse((object) => {
        const mesh = object as THREE.Mesh;
        mesh.geometry?.dispose?.();
      });
      disposeMaterialCache();
      renderer.dispose();
      canvas.remove();
    },
  };
}

function structuralKey(snapshot: OfficeSnapshot) {
  return [
    snapshot.rooms.map((room) => `${room.id}:${room.x},${room.y},${room.width},${room.height}`).join("|"),
    snapshot.objects.length,
    snapshot.workstations.length,
    snapshot.employees.map((employee) => employee.workstation_id).join("|"),
  ].join("#");
}

export function Office3D({
  snapshot,
  selectedEmployeeId,
  selectedRoomId,
  selectedPlacementId = null,
  onSelectEmployee,
  onSelectRoom,
  onFloorClick,
  onSelectPlacement,
  onDropCharacter,
  onUnsupported,
}: Props) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const overlayRef = useRef<HTMLDivElement | null>(null);
  const engineRef = useRef<Engine | null>(null);
  const structureRef = useRef<string>("");
  const callbacks = useRef<Callbacks>({ onSelectEmployee, onSelectRoom, onFloorClick, onSelectPlacement, onDropCharacter });
  const [floor, setFloor] = useState(1);
  const [mode, setMode] = useState<ViewMode>(() => {
    const saved = typeof window !== "undefined" ? window.localStorage.getItem(MODE_KEY) : null;
    // first visit opens close on one room, like a life-sim
    return saved === "stack" || saved === "detail" ? saved : "room";
  });
  const [room, setRoom] = useState<RoomFocus | null>(null);
  const [floorNames, setFloorNames] = useState<{ name: string; count: number }[]>([]);

  useEffect(() => {
    callbacks.current = { onSelectEmployee, onSelectRoom, onFloorClick, onSelectPlacement, onDropCharacter };
  }, [onSelectEmployee, onSelectRoom, onFloorClick, onSelectPlacement, onDropCharacter]);

  useEffect(() => {
    const host = hostRef.current;
    const overlay = overlayRef.current;
    if (!host || !overlay) return;
    const onView = (nextFloor: number, nextMode: ViewMode, nextRoom: RoomFocus | null) => {
      setFloor(nextFloor);
      setMode(nextMode);
      setRoom(nextRoom);
      try {
        window.localStorage.setItem(MODE_KEY, nextMode);
      } catch {
        // storage may be unavailable (private mode); the choice just isn't remembered
      }
    };
    try {
      engineRef.current = createEngine(host, overlay, callbacks, mode, onView);
    } catch {
      onUnsupported?.();
      return;
    }
    return () => {
      engineRef.current?.dispose();
      engineRef.current = null;
      structureRef.current = "";
    };
    // The engine lives for the lifetime of the component; data flows in through the effects below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const engine = engineRef.current;
    if (!engine) return;
    const key = structuralKey(snapshot);
    const structural = key !== structureRef.current;
    structureRef.current = key;
    engine.setSnapshot(snapshot, structural);
    if (structural) {
      const layout = buildLayout(snapshot);
      setFloorNames(
        layout.floors.map((plan, level) => ({
          name: plan.name,
          count: snapshot.employees.filter((employee) => toLayout(snapshot, layout, employee.position?.x ?? 0, employee.position?.y ?? 0).floor === level).length,
        })),
      );
    }
  }, [snapshot]);

  useEffect(() => {
    engineRef.current?.setSelection(selectedEmployeeId, selectedRoomId);
  }, [selectedEmployeeId, selectedRoomId]);

  useEffect(() => {
    engineRef.current?.setPlacementSelection(selectedPlacementId);
  }, [selectedPlacementId]);

  return (
    <div className="relative h-full w-full overflow-hidden bg-[radial-gradient(ellipse_at_top,#f8fafc_0%,#e2e8f0_55%,#cbd5e1_100%)]">
      <div ref={hostRef} className="absolute inset-0" />
      <div ref={overlayRef} className="pointer-events-none absolute inset-0 z-0 overflow-hidden" />
      {mode === "room" && room ? (
        <div className="absolute left-1/2 top-3 z-10 flex -translate-x-1/2 items-center gap-1 rounded-xl border border-black/5 bg-white/90 p-1 shadow-md backdrop-blur">
          <button
            type="button"
            aria-label="Ruangan sebelumnya"
            onClick={() => engineRef.current?.stepRoom(-1)}
            className="flex size-8 items-center justify-center rounded-lg text-slate-600 transition hover:bg-slate-100"
          >
            <ChevronLeft className="size-4" />
          </button>
          <div className="min-w-[190px] px-2 text-center">
            <div className="flex items-center justify-center gap-1.5 text-[13px] font-bold text-slate-800">
              <span className="inline-block size-2.5 rounded-full" style={{ background: room.color }} />
              {room.name}
            </div>
            <div className="text-[10px] text-slate-500">
              {room.floorName} · {room.people} orang · {room.index + 1}/{room.total}
            </div>
          </div>
          <button
            type="button"
            aria-label="Ruangan berikutnya"
            onClick={() => engineRef.current?.stepRoom(1)}
            className="flex size-8 items-center justify-center rounded-lg text-slate-600 transition hover:bg-slate-100"
          >
            <ChevronRight className="size-4" />
          </button>
        </div>
      ) : null}
      <div className="absolute left-3 top-3 z-10 flex flex-col gap-1.5">
        <div className="flex rounded-lg border border-black/5 bg-white/85 p-0.5 text-[11px] font-semibold shadow-sm backdrop-blur" role="group" aria-label="Mode tampilan">
          {(
            [
              ["stack", "Gedung", Building2],
              ["detail", "Lantai", LayoutGrid],
              ["room", "Ruangan", DoorOpen],
            ] as const
          ).map(([value, label, Icon]) => (
            <button
              key={value}
              type="button"
              aria-pressed={mode === value}
              onClick={() => engineRef.current?.setMode(value)}
              className={`flex flex-1 items-center justify-center gap-1.5 rounded-md px-2.5 py-1 transition ${
                mode === value ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-white"
              }`}
            >
              <Icon className="size-3.5" />
              {label}
            </button>
          ))}
        </div>
        {floorNames
          .map((item, level) => ({ ...item, level }))
          .reverse()
          .map((item) => (
            <button
              key={item.level}
              type="button"
              onClick={() => engineRef.current?.setFloor(item.level)}
              className={`flex items-center justify-between gap-3 rounded-lg border px-3 py-1.5 text-left text-[11px] font-semibold shadow-sm backdrop-blur transition ${
                mode !== "stack" && floor === item.level
                  ? "border-teal-500/40 bg-teal-600 text-white"
                  : "border-black/5 bg-white/85 text-slate-700 hover:bg-white"
              }`}
            >
              <span>{item.name}</span>
              <span className={mode !== "stack" && floor === item.level ? "text-teal-100" : "text-slate-400"}>{item.count} orang</span>
            </button>
          ))}
      </div>
      <div className="pointer-events-none absolute inset-x-0 bottom-3 z-10 flex items-end justify-between gap-3 px-3">
        <div className="pointer-events-auto flex items-center gap-1.5 rounded-lg border border-black/5 bg-white/85 p-1 shadow-sm backdrop-blur">
          <button type="button" aria-label="Perkecil" onClick={() => engineRef.current?.zoomBy(1 / 1.18)} className="flex size-7 items-center justify-center rounded text-slate-600 transition hover:bg-slate-100">
            <Minus className="size-3.5" />
          </button>
          <button type="button" aria-label="Tampilan awal" onClick={() => engineRef.current?.reset()} className="flex size-7 items-center justify-center rounded text-slate-600 transition hover:bg-slate-100">
            <RotateCcw className="size-3.5" />
          </button>
          <button type="button" aria-label="Perbesar" onClick={() => engineRef.current?.zoomBy(1.18)} className="flex size-7 items-center justify-center rounded text-slate-600 transition hover:bg-slate-100">
            <Plus className="size-3.5" />
          </button>
        </div>
        <div className="pointer-events-none rounded-lg border border-black/5 bg-white/80 px-2.5 py-1.5 text-[10px] leading-relaxed text-slate-500 shadow-sm backdrop-blur">
          {mode === "stack"
            ? "Klik nama lantai untuk masuk · G ganti mode · Scroll untuk zoom · Esc menutup"
            : mode === "room"
              ? "← → pindah ruangan · Klik nama ruangan untuk menyorotnya · Scroll untuk zoom · G ganti mode"
              : "Geser untuk memindah · Scroll untuk zoom · PageUp/PageDown ganti lantai · G ganti mode"}
        </div>
      </div>
    </div>
  );
}

