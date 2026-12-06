// Presentation layout for the 3D office: the backend keeps one flat grid, this module
// re-arranges its rooms into a two-storey building (common areas downstairs, departments
// upstairs) and maps positions both ways so moves and clicks still use backend coordinates.
import type { OfficeRoom, OfficeSnapshot, OfficeWorkstation } from "@/lib/office-types";

export type FloorPoint = { floor: number; x: number; y: number };

export type PlacedRoom = {
  room: OfficeRoom;
  floor: number;
  x: number;
  y: number;
  width: number;
  height: number;
  /** Door tiles in layout coordinates. */
  doors: { x: number; y: number }[];
};

export type FloorPlan = {
  level: number;
  name: string;
  width: number;
  height: number;
  rooms: PlacedRoom[];
  /** A staircase rises from this floor to the one above. */
  stairsUp: boolean;
  /** The staircase from the floor below arrives through an opening in this floor. */
  stairsDown: boolean;
  /** Where the flight is (the same on every floor). */
  stairs: Stairs;
};

/**
 * The staircase in the hall on the left (layout coordinates): a straight flight between x0..x1
 * from `foot` at the front (y1 side) of the lower floor, rising away from the camera toward y0,
 * to `top` behind it on the floor above, which has an opening over the flight. The steps face the
 * camera, so the flight reads as stairs. Replaces the old elevator.
 */
export type Stairs = {
  x0: number;
  x1: number;
  y0: number;
  y1: number;
  /** Where a climber starts on the lower floor. */
  foot: { x: number; y: number };
  /** Where a climber steps off on the upper floor. */
  top: { x: number; y: number };
};

/** Width of the hall on the left of every floor: the stairs plus a walkway beside them. */
const HALL = 5;
const STAIR_RUN = 6;

/** The flight sits at the front of the hall, its foot near the front edge of the smallest floor. */
function stairsFor(floors: { height: number }[]): Stairs {
  const front = Math.min(...floors.map((plan) => plan.height));
  const y1 = Math.max(Math.floor(front - 1.6) + 0.4, STAIR_RUN + 2.4);
  const y0 = y1 - STAIR_RUN;
  const x0 = 0.8;
  const x1 = 3.8;
  const x = (x0 + x1) / 2;
  return { x0, x1, y0, y1, foot: { x, y: y1 + 0.5 }, top: { x, y: y0 - 0.6 } };
}

export type BuildingLayout = {
  floors: FloorPlan[];
  rooms: Map<string, PlacedRoom>;
};

const GROUND_ZONES = new Set(["lobby", "lounge", "meeting", "office", "infrastructure"]);

export function floorForRoom(room: OfficeRoom) {
  return GROUND_ZONES.has(room.zone_type) ? 0 : 1;
}

const FLOOR_NAMES = ["Lantai 1 · Umum", "Lantai 2 · Departemen"];

/** Grid-pack rooms with one-tile corridors around every room and a stair hall on the left. */
export function buildLayout(snapshot: OfficeSnapshot): BuildingLayout {
  const byFloor: OfficeRoom[][] = [[], []];
  const order = (room: OfficeRoom) => room.y * 1000 + room.x;
  for (const room of snapshot.rooms.slice().sort((a, b) => order(a) - order(b))) {
    byFloor[floorForRoom(room)].push(room);
  }
  // Put the reception first so it sits next to the entrance and the stairs.
  byFloor[0].sort((a, b) => Number(b.zone_type === "lobby") - Number(a.zone_type === "lobby"));

  const doorTiles = snapshot.tiles.filter((tile) => tile.tile_type === "door");
  const rooms = new Map<string, PlacedRoom>();
  const floors: FloorPlan[] = byFloor.map((list, level) => {
    const columns = Math.max(1, Math.ceil(Math.sqrt(list.length * 1.6)));
    const cell = Math.max(7, ...list.map((room) => Math.max(room.width, room.height))) + 1;
    // the stair hall on the left
    const hall = HALL;
    const placed: PlacedRoom[] = list.map((room, index) => {
      const col = index % columns;
      const row = Math.floor(index / columns);
      const x = hall + 1 + col * cell;
      const y = 1 + row * cell;
      const doors = doorTiles
        .filter(
          (tile) =>
            tile.room_id === room.id ||
            (tile.x >= room.x && tile.x < room.x + room.width && tile.y >= room.y && tile.y < room.y + room.height),
        )
        .map((tile) => ({ x: x + (tile.x - room.x), y: y + (tile.y - room.y) }))
        .filter((door) => door.x >= x && door.x < x + room.width && door.y >= y && door.y < y + room.height);
      if (doors.length === 0) doors.push({ x: x + Math.floor(room.width / 2), y: y + room.height - 1 });
      const item: PlacedRoom = { room, floor: level, x, y, width: room.width, height: room.height, doors };
      rooms.set(room.id, item);
      return item;
    });
    const rows = Math.max(1, Math.ceil(list.length / columns));
    const width = hall + 1 + Math.min(columns, Math.max(list.length, 1)) * cell;
    const height = Math.max(1 + rows * cell, 9);
    return {
      level,
      name: FLOOR_NAMES[level] ?? `Lantai ${level + 1}`,
      width,
      height,
      rooms: placed,
      stairsUp: level < byFloor.length - 1,
      stairsDown: level > 0,
      stairs: null as unknown as Stairs,
    };
  });
  const stairs = stairsFor(floors);
  for (const plan of floors) {
    plan.stairs = stairs;
    // the floor reaches past the foot of the flight, so there is room to step on
    plan.height = Math.max(plan.height, Math.ceil(stairs.foot.y + 1));
  }
  return { floors, rooms };
}

function roomAtOriginal(snapshot: OfficeSnapshot, x: number, y: number) {
  const tx = Math.floor(x);
  const ty = Math.floor(y);
  return snapshot.rooms.find(
    (room) => tx >= room.x && tx < room.x + room.width && ty >= room.y && ty < room.y + room.height,
  );
}

/** Backend coordinates -> layout coordinates. Corridor positions snap outside the nearest room's door. */
export function toLayout(snapshot: OfficeSnapshot, layout: BuildingLayout, x: number, y: number): FloorPoint {
  const room = roomAtOriginal(snapshot, x, y);
  if (room) {
    const placed = layout.rooms.get(room.id);
    if (placed) return { floor: placed.floor, x: placed.x + (x - room.x), y: placed.y + (y - room.y) };
  }
  let best: OfficeRoom | undefined;
  let bestDistance = Number.POSITIVE_INFINITY;
  for (const candidate of snapshot.rooms) {
    const cx = Math.max(candidate.x, Math.min(x, candidate.x + candidate.width));
    const cy = Math.max(candidate.y, Math.min(y, candidate.y + candidate.height));
    const distance = Math.hypot(cx - x, cy - y);
    if (distance < bestDistance) {
      bestDistance = distance;
      best = candidate;
    }
  }
  const placed = best ? layout.rooms.get(best.id) : undefined;
  if (!placed) return { floor: 0, x: 2.5, y: 2.5 };
  const door = placed.doors[0];
  const below = door.y === placed.y + placed.height - 1;
  return { floor: placed.floor, x: door.x + 0.5, y: below ? door.y + 1.5 : door.y + 0.5 };
}

/** Layout tile -> backend tile, for room tiles only (corridors are presentation-only). */
export function toOriginalTile(layout: BuildingLayout, floor: number, x: number, y: number) {
  for (const placed of layout.floors[floor]?.rooms ?? []) {
    if (x >= placed.x && x < placed.x + placed.width && y >= placed.y && y < placed.y + placed.height) {
      return { x: placed.room.x + (x - placed.x), y: placed.room.y + (y - placed.y), roomId: placed.room.id };
    }
  }
  return null;
}

export function stationInLayout(layout: BuildingLayout, station: OfficeWorkstation) {
  const placed = layout.rooms.get(station.room_id);
  if (!placed) return null;
  return {
    floor: placed.floor,
    x: placed.x + (station.x - placed.room.x),
    y: placed.y + (station.y - placed.room.y),
  };
}

// ---------------------------------------------------------------- walking

type Grid = { plan: FloorPlan; roomAt: (x: number, y: number) => PlacedRoom | null; doorSet: Set<string> };

function makeGrid(plan: FloorPlan): Grid {
  const doorSet = new Set(plan.rooms.flatMap((room) => room.doors.map((door) => `${door.x},${door.y}`)));
  const roomAt = (x: number, y: number) =>
    plan.rooms.find((room) => x >= room.x && x < room.x + room.width && y >= room.y && y < room.y + room.height) ??
    null;
  return { plan, roomAt, doorSet };
}

const gridCache = new WeakMap<FloorPlan, Grid>();

function gridFor(plan: FloorPlan) {
  let grid = gridCache.get(plan);
  if (!grid) {
    grid = makeGrid(plan);
    gridCache.set(plan, grid);
  }
  return grid;
}

/** Tiles taken by the flight going up (on the lower floor) or the opening over it (upper floor). */
function stairBlocked(plan: FloorPlan, x: number, y: number) {
  const stairs = plan.stairs;
  if (x < Math.floor(stairs.x0) || x >= Math.ceil(stairs.x1)) return false;
  if (plan.stairsDown && y >= Math.floor(stairs.y0) && y < Math.ceil(stairs.y1)) return true;
  // the low first step, at the front, can be walked round at the foot
  return plan.stairsUp && y >= Math.floor(stairs.y0) && y < Math.floor(stairs.y1);
}

function canStep(grid: Grid, ax: number, ay: number, bx: number, by: number) {
  if (bx < 0 || by < 0 || bx >= grid.plan.width || by >= grid.plan.height) return false;
  if (stairBlocked(grid.plan, bx, by)) return false;
  const ra = grid.roomAt(ax, ay);
  const rb = grid.roomAt(bx, by);
  if (ra === rb) return true;
  // crossing a room boundary is only allowed through a door tile
  if (ra && !grid.doorSet.has(`${ax},${ay}`)) return false;
  if (rb && !grid.doorSet.has(`${bx},${by}`)) return false;
  return true;
}

/** A* over one floor; returns tile-centre waypoints ending exactly at `to`. */
export function findFloorPath(plan: FloorPlan, from: { x: number; y: number }, to: { x: number; y: number }) {
  const grid = gridFor(plan);
  const sx = Math.floor(from.x);
  const sy = Math.floor(from.y);
  const gx = Math.floor(to.x);
  const gy = Math.floor(to.y);
  const key = (x: number, y: number) => y * 4096 + x;
  const open: { x: number; y: number; f: number }[] = [{ x: sx, y: sy, f: 0 }];
  const came = new Map<number, number>();
  const cost = new Map<number, number>([[key(sx, sy), 0]]);
  const closed = new Set<number>();
  let found = false;
  let guard = 0;
  while (open.length > 0 && guard < 20000) {
    guard += 1;
    open.sort((a, b) => a.f - b.f);
    const current = open.shift()!;
    const ck = key(current.x, current.y);
    if (closed.has(ck)) continue;
    closed.add(ck);
    if (current.x === gx && current.y === gy) {
      found = true;
      break;
    }
    for (const [dx, dy] of [
      [1, 0],
      [-1, 0],
      [0, 1],
      [0, -1],
    ]) {
      const nx = current.x + dx;
      const ny = current.y + dy;
      if (!canStep(grid, current.x, current.y, nx, ny)) continue;
      const nk = key(nx, ny);
      const g = (cost.get(ck) ?? 0) + 1;
      if (g >= (cost.get(nk) ?? Number.POSITIVE_INFINITY)) continue;
      cost.set(nk, g);
      came.set(nk, ck);
      open.push({ x: nx, y: ny, f: g + Math.abs(gx - nx) + Math.abs(gy - ny) });
    }
  }
  if (!found) return [{ x: to.x, y: to.y }];
  const tiles: { x: number; y: number }[] = [];
  let cursor = key(gx, gy);
  while (cursor !== key(sx, sy)) {
    tiles.push({ x: (cursor % 4096) + 0.5, y: Math.floor(cursor / 4096) + 0.5 });
    const previous = came.get(cursor);
    if (previous === undefined) break;
    cursor = previous;
  }
  tiles.reverse();
  if (tiles.length > 0) tiles.pop();
  tiles.push({ x: to.x, y: to.y });
  return tiles;
}

export type Leg = { floor: number; path: { x: number; y: number }[] };

/**
 * Route between two layout points. Between floors it goes by the stairs, one flight per floor:
 * each leg ends at the stairs and the next starts at the other end of the flight.
 */
export function planRoute(layout: BuildingLayout, from: FloorPoint, to: FloorPoint): Leg[] {
  if (from.floor === to.floor) {
    return [{ floor: from.floor, path: findFloorPath(layout.floors[from.floor], from, to) }];
  }
  const legs: Leg[] = [];
  const step = to.floor > from.floor ? 1 : -1;
  let at: { x: number; y: number } = from;
  for (let floor = from.floor; floor !== to.floor; floor += step) {
    // going up you leave from the foot of the flight; going down, from its top
    const stairs = layout.floors[floor].stairs;
    const exit = step > 0 ? stairs.foot : stairs.top;
    legs.push({ floor, path: findFloorPath(layout.floors[floor], at, exit) });
    at = step > 0 ? stairs.top : stairs.foot;
  }
  legs.push({ floor: to.floor, path: findFloorPath(layout.floors[to.floor], at, to) });
  return legs;
}
