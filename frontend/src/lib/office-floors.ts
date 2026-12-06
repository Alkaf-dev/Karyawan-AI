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
  /** The flight up to the floor above, if there is one. */
  stairs: Stairs | null;
  /** Where the floor is drawn: shifted back (z) so it sits behind the floor below. */
  offsetZ: number;
};

/**
 * Floors are drawn split-level: each floor sits one storey up and directly behind the one below
 * (its front edge on the lower floor's back edge), so every floor shows whole and the stairs join
 * them in plain view. A floor's staircase stands in the back-left corner of its hall, rising away
 * from the camera through the back wall onto the front-left corner of the floor above.
 */
export type Stairs = {
  x0: number;
  x1: number;
  /** The flight spans y0 (its top, the back edge) .. y1 (its foot) on the lower floor. */
  y0: number;
  y1: number;
  /** Where a climber starts, on the lower floor. */
  foot: { x: number; y: number };
  /** Where the flight ends past the back edge, in the lower floor's coordinates. */
  over: { x: number; y: number };
  /** Where a climber steps off, on the upper floor (its front-left corner). */
  top: { x: number; y: number };
};

/** Width of the hall on the left of every floor: the stairs plus a walkway beside them. */
const HALL = 5;
const STAIR_RUN = 6;

function stairsBetween(upper: { height: number }): Stairs {
  const x0 = 1;
  const x1 = 4;
  const x = (x0 + x1) / 2;
  return {
    x0,
    x1,
    y0: 0,
    y1: STAIR_RUN,
    foot: { x, y: STAIR_RUN + 0.5 },
    over: { x, y: -0.6 },
    top: { x, y: upper.height - 0.6 },
  };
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
      stairs: null,
      offsetZ: 0,
    };
  });
  floors.forEach((plan, level) => {
    const upper = floors[level + 1];
    if (upper) {
      plan.stairs = stairsBetween(upper);
      // room to step onto the flight at its foot
      plan.height = Math.max(plan.height, Math.ceil(plan.stairs.foot.y + 1));
    }
  });
  floors.forEach((plan, level) => {
    // each floor's front edge meets the back edge of the floor below
    if (level > 0) plan.offsetZ = floors[level - 1].offsetZ - plan.height;
  });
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
/** Tiles under the flight up (its low first step, at the front, can be walked round). */
function stairBlocked(plan: FloorPlan, x: number, y: number) {
  const stairs = plan.stairs;
  if (!stairs || x < Math.floor(stairs.x0) || x >= Math.ceil(stairs.x1)) return false;
  return y >= Math.floor(stairs.y0) && y < Math.floor(stairs.y1);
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
    // the flight belongs to the lower of the two floors
    const stairs = layout.floors[step > 0 ? floor : floor - 1].stairs!;
    const exit = step > 0 ? stairs.foot : stairs.top;
    legs.push({ floor, path: findFloorPath(layout.floors[floor], at, exit) });
    at = step > 0 ? stairs.top : stairs.foot;
  }
  legs.push({ floor: to.floor, path: findFloorPath(layout.floors[to.floor], at, to) });
  return legs;
}
