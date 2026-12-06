// Drawing helpers for the isometric "AI Business City" office: floors, walls, cubicles,
// furniture and people. Everything is vector-drawn with Pixi Graphics, in world space,
// so it stays crisp at any zoom level.
import type * as Pixi from "pixi.js";

import type { OfficeObject, OfficeRoom, OfficeWorkstation } from "@/lib/office-types";

export const TILE_W = 44;
export const TILE_H = 22;
export const HALF_W = TILE_W / 2;
export const HALF_H = TILE_H / 2;

export const BACK_WALL_HEIGHT = 22;
export const FRONT_WALL_HEIGHT = 6;

export function isoPoint(x: number, y: number) {
  return { x: (x - y) * HALF_W, y: (x + y) * HALF_H };
}

/** Screen point of a world position lifted `z` pixels above the floor. */
export function lifted(x: number, y: number, z: number) {
  const point = isoPoint(x, y);
  return { x: point.x, y: point.y - z };
}

export function colorNumber(value: string | undefined | null, fallback: number) {
  if (!value) return fallback;
  const parsed = Number.parseInt(value.replace("#", ""), 16);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export function mix(a: number, b: number, amount: number) {
  const ar = (a >> 16) & 255;
  const ag = (a >> 8) & 255;
  const ab = a & 255;
  const br = (b >> 16) & 255;
  const bg = (b >> 8) & 255;
  const bb = b & 255;
  const r = Math.round(ar + (br - ar) * amount);
  const g = Math.round(ag + (bg - ag) * amount);
  const bl = Math.round(ab + (bb - ab) * amount);
  return (r << 16) | (g << 8) | bl;
}

export const shade = (color: number, amount: number) => mix(color, 0x000000, amount);
export const tint = (color: number, amount: number) => mix(color, 0xffffff, amount);

export function hashString(value: string) {
  let hash = 2166136261;
  for (let i = 0; i < value.length; i += 1) {
    hash ^= value.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return Math.abs(hash);
}

const OUTLINE = { color: 0x1a1208, alpha: 0.28, width: 0.8 };

/**
 * Axis-aligned box on the iso grid. (x, y) is the north corner, w along +x, d along +y,
 * `base` and `h` are pixel elevations. Only the three visible faces are drawn.
 */
export function box(
  g: Pixi.Graphics,
  x: number,
  y: number,
  w: number,
  d: number,
  h: number,
  color: number,
  base = 0,
  options: { top?: number; outline?: boolean } = {},
) {
  const top = base + h;
  const a = lifted(x, y, top);
  const b = lifted(x + w, y, top);
  const c = lifted(x + w, y + d, top);
  const dd = lifted(x, y + d, top);
  const cb = lifted(x + w, y + d, base);
  const db = lifted(x, y + d, base);
  const bb = lifted(x + w, y, base);
  const stroke = options.outline === false ? undefined : OUTLINE;
  // +y face (faces down-left on screen)
  g.poly([dd.x, dd.y, c.x, c.y, cb.x, cb.y, db.x, db.y]).fill({ color: shade(color, 0.22) });
  if (stroke) g.stroke(stroke);
  // +x face (faces down-right on screen)
  g.poly([c.x, c.y, b.x, b.y, bb.x, bb.y, cb.x, cb.y]).fill({ color: shade(color, 0.38) });
  if (stroke) g.stroke(stroke);
  g.poly([a.x, a.y, b.x, b.y, c.x, c.y, dd.x, dd.y]).fill({ color: options.top ?? color });
  if (stroke) g.stroke(stroke);
}

/** Flat diamond/rectangle lying on the floor (or at elevation z). */
export function flat(
  g: Pixi.Graphics,
  x: number,
  y: number,
  w: number,
  d: number,
  color: number,
  alpha = 1,
  z = 0,
) {
  const a = lifted(x, y, z);
  const b = lifted(x + w, y, z);
  const c = lifted(x + w, y + d, z);
  const dd = lifted(x, y + d, z);
  g.poly([a.x, a.y, b.x, b.y, c.x, c.y, dd.x, dd.y]).fill({ color, alpha });
}

/** A quad drawn on the +y face plane of a box (u along x, v as height in px). */
function facePoly(
  g: Pixi.Graphics,
  x: number,
  y: number,
  u0: number,
  u1: number,
  v0: number,
  v1: number,
  color: number,
  alpha = 1,
) {
  const p1 = lifted(x + u0, y, v1);
  const p2 = lifted(x + u1, y, v1);
  const p3 = lifted(x + u1, y, v0);
  const p4 = lifted(x + u0, y, v0);
  g.poly([p1.x, p1.y, p2.x, p2.y, p3.x, p3.y, p4.x, p4.y]).fill({ color, alpha });
}

// ---------------------------------------------------------------- floors

export function roomFloorStyle(room: OfficeRoom | undefined) {
  const accent = colorNumber(room?.color, 0x5eead4);
  const zone = room?.zone_type ?? "corridor";
  if (zone === "department" || zone === "office") {
    return { kind: "carpet" as const, base: mix(accent, 0x4a5560, 0.74) };
  }
  if (zone === "infrastructure") return { kind: "tile" as const, base: 0x3a464f };
  if (zone === "studio") return { kind: "tile" as const, base: 0x2f2a33 };
  return { kind: "wood" as const, base: 0xa77a4e };
}

export function drawFloorTile(
  g: Pixi.Graphics,
  x: number,
  y: number,
  tileType: string,
  room: OfficeRoom | undefined,
) {
  if (tileType === "corridor" || !room) {
    const base = (x + y) % 2 === 0 ? 0x77818a : 0x6f7982;
    flat(g, x, y, 1, 1, base);
    flat(g, x + 0.04, y + 0.04, 0.92, 0.92, tint(base, 0.05), 1);
    return;
  }
  if (tileType === "door") {
    // same floor as the room, with a soft doormat in the room's colour
    const style = roomFloorStyle(room);
    flat(g, x, y, 1, 1, style.base);
    flat(g, x + 0.2, y + 0.2, 0.6, 0.6, mix(colorNumber(room.color, 0x5eead4), 0x2b2b2b, 0.55), 0.85);
    return;
  }
  const style = roomFloorStyle(room);
  if (style.kind === "carpet") {
    const base = (x * 7 + y * 3) % 5 === 0 ? tint(style.base, 0.03) : style.base;
    flat(g, x, y, 1, 1, base);
  } else if (style.kind === "tile") {
    const base = (x + y) % 2 === 0 ? style.base : tint(style.base, 0.06);
    flat(g, x, y, 1, 1, base);
    flat(g, x + 0.05, y + 0.05, 0.9, 0.9, tint(base, 0.03));
  } else {
    // wooden planks running along +x
    const planks = 3;
    for (let i = 0; i < planks; i += 1) {
      const tone = (x * 5 + y * 3 + i * 7) % 3;
      const color = tone === 0 ? style.base : tone === 1 ? shade(style.base, 0.08) : tint(style.base, 0.06);
      flat(g, x, y + i / planks, 1, 1 / planks - 0.015, color);
    }
  }
}

// ---------------------------------------------------------------- walls

const WALL_COLOR = 0xe6dccb;
const WALL_CAP = 0xf5efe4;

export type WallSegment = { graphics: Pixi.Graphics; depth: number };

/**
 * Walls are split into one-tile segments so each piece depth-sorts correctly against people
 * walking in the corridors. Back walls (north/west) are tall, front walls are cut down low
 * like a dollhouse so the interior stays visible.
 */
export function buildRoomWalls(
  PIXI: typeof Pixi,
  room: OfficeRoom,
  doors: Set<string>,
): WallSegment[] {
  const segments: WallSegment[] = [];
  const t = 0.1;
  const accent = colorNumber(room.color, 0x5eead4);
  const isDoor = (x: number, y: number) => doors.has(`${x},${y}`);

  // north wall (along +x at y = room.y)
  for (let i = 0; i < room.width; i += 1) {
    const x = room.x + i;
    if (isDoor(x, room.y)) continue;
    const g = new PIXI.Graphics();
    box(g, x, room.y, 1, t, BACK_WALL_HEIGHT, WALL_COLOR, 0, { top: WALL_CAP });
    // skirting board
    facePoly(g, x, room.y + t, 0, 1, 0, 2.5, shade(WALL_COLOR, 0.35));
    if (i === Math.floor(room.width / 2) - 1 && room.width >= 4) {
      // framed picture in the room's accent colour
      facePoly(g, x + 0.5, room.y + t, 0, 1, 9, 18, 0x3b2a1c);
      facePoly(g, x + 0.5, room.y + t, 0.06, 0.94, 10, 17, mix(accent, 0xffffff, 0.25));
      facePoly(g, x + 0.5, room.y + t, 0.18, 0.62, 11.5, 14.5, shade(accent, 0.3), 0.8);
    }
    if (room.y <= 1 && i % 3 === 1) {
      // windows on the outer wall
      facePoly(g, x, room.y + t, 0.18, 0.82, 7, 19, 0x9fd8ec, 0.85);
      facePoly(g, x, room.y + t, 0.48, 0.52, 7, 19, WALL_CAP);
    }
    segments.push({ graphics: g, depth: x + 0.5 + room.y });
  }

  // west wall (along +y at x = room.x)
  for (let j = 0; j < room.height; j += 1) {
    const y = room.y + j;
    if (isDoor(room.x, y)) continue;
    const g = new PIXI.Graphics();
    box(g, room.x, y, t, 1, BACK_WALL_HEIGHT, WALL_COLOR, 0, { top: WALL_CAP });
    segments.push({ graphics: g, depth: room.x + y + 0.5 });
  }

  // low front walls (south and east) with door gaps
  const southY = room.y + room.height - t;
  for (let i = 0; i < room.width; i += 1) {
    const x = room.x + i;
    if (isDoor(x, room.y + room.height - 1)) continue;
    const g = new PIXI.Graphics();
    box(g, x, southY, 1, t, FRONT_WALL_HEIGHT, WALL_COLOR, 0, { top: WALL_CAP });
    segments.push({ graphics: g, depth: x + 0.5 + room.y + room.height });
  }
  const eastX = room.x + room.width - t;
  for (let j = 0; j < room.height; j += 1) {
    const y = room.y + j;
    if (isDoor(room.x + room.width - 1, y)) continue;
    const g = new PIXI.Graphics();
    box(g, eastX, y, t, 1, FRONT_WALL_HEIGHT, WALL_COLOR, 0, { top: WALL_CAP });
    segments.push({ graphics: g, depth: room.x + room.width + y + 0.5 });
  }
  return segments;
}

// ---------------------------------------------------------------- props

const WOOD = 0xb5885a;
const DARK_WOOD = 0x6e4a2f;
const METAL = 0x8b95a0;
const PLASTIC_DARK = 0x2b3138;

export function drawPlant(g: Pixi.Graphics, cx: number, cy: number, seed: number, size = 1) {
  const potColors = [0xc2703d, 0xe8e2d6, 0x4a6b7c, 0x8a5a44];
  const pot = potColors[seed % potColors.length];
  const s = 0.32 * size;
  box(g, cx - s / 2, cy - s / 2, s, s, 7 * size, pot);
  const top = lifted(cx, cy, 7 * size);
  const leaf = [0x2f7a4a, 0x3f9b5f, 0x55b072, 0x24603a];
  const blobs = [
    [0, -9, 6.5],
    [-5, -6, 5],
    [5, -6, 5],
    [-3, -13, 4.5],
    [3, -14, 4.2],
    [0, -4, 5],
  ];
  blobs.forEach(([dx, dy, r], i) => {
    g.circle(top.x + dx * size, top.y + dy * size, r * size).fill({ color: leaf[(i + seed) % leaf.length] });
  });
  if (seed % 2 === 0) {
    // a few flowers
    const flower = [0xf472b6, 0xfbbf24, 0xf8fafc][seed % 3];
    g.circle(top.x - 3 * size, top.y - 12 * size, 1.6 * size).fill({ color: flower });
    g.circle(top.x + 4 * size, top.y - 9 * size, 1.6 * size).fill({ color: flower });
    g.circle(top.x + 1 * size, top.y - 16 * size, 1.5 * size).fill({ color: flower });
  }
}

function drawVase(g: Pixi.Graphics, x: number, y: number, z: number, seed: number) {
  const p = lifted(x, y, z);
  const vase = [0x93c5fd, 0xf9a8d4, 0xfde68a][seed % 3];
  g.roundRect(p.x - 1.6, p.y - 5, 3.2, 5, 1.2).fill({ color: vase }).stroke(OUTLINE);
  g.moveTo(p.x, p.y - 5).lineTo(p.x - 1.5, p.y - 9).stroke({ color: 0x3f9b5f, width: 0.8 });
  g.moveTo(p.x, p.y - 5).lineTo(p.x + 1.8, p.y - 8.5).stroke({ color: 0x3f9b5f, width: 0.8 });
  g.circle(p.x - 1.5, p.y - 9.5, 1.3).fill({ color: 0xf43f5e });
  g.circle(p.x + 1.8, p.y - 9, 1.3).fill({ color: 0xfbbf24 });
}

function drawMug(g: Pixi.Graphics, x: number, y: number, z: number, color: number) {
  const p = lifted(x, y, z);
  g.roundRect(p.x - 1.3, p.y - 3, 2.6, 3, 0.6).fill({ color }).stroke(OUTLINE);
  g.circle(p.x + 1.8, p.y - 1.6, 0.9).stroke({ color, width: 0.7 });
}

function drawPapers(g: Pixi.Graphics, x: number, y: number, z: number) {
  flat(g, x, y, 0.18, 0.13, 0xf8fafc, 1, z);
  flat(g, x + 0.03, y + 0.02, 0.18, 0.13, 0xe2e8f0, 1, z + 0.4);
}

/** Desk legs + top. Returns the elevation of the desk surface. */
function deskFrame(g: Pixi.Graphics, x: number, y: number, w: number, d: number, color: number, height = 9) {
  const leg = 0.05;
  const legColor = shade(color, 0.45);
  box(g, x + 0.02, y + d - leg - 0.02, leg, leg, height, legColor);
  box(g, x + w - leg - 0.02, y + d - leg - 0.02, leg, leg, height, legColor);
  box(g, x + w - leg - 0.02, y + 0.02, leg, leg, height, legColor);
  box(g, x, y, w, d, 1.6, color, height);
  return height + 1.6;
}

export type ScreenRef = { graphics: Pixi.Graphics; x: number; y: number; w: number; z0: number; z1: number };

function drawMonitor(
  g: Pixi.Graphics,
  PIXI: typeof Pixi,
  screens: ScreenRef[],
  container: Pixi.Container,
  x: number,
  y: number,
  w: number,
  surface: number,
) {
  // stand
  box(g, x + w / 2 - 0.04, y + 0.04, 0.08, 0.06, 3, PLASTIC_DARK, surface);
  // panel facing +y (towards the person sitting south of the desk)
  box(g, x, y, w, 0.05, 8, PLASTIC_DARK, surface + 2.5);
  const screen = new PIXI.Graphics();
  container.addChild(screen);
  screens.push({ graphics: screen, x, y: y + 0.05, w, z0: surface + 3.3, z1: surface + 9.8 });
}

function drawLaptop(
  g: Pixi.Graphics,
  PIXI: typeof Pixi,
  screens: ScreenRef[],
  container: Pixi.Container,
  x: number,
  y: number,
  surface: number,
) {
  box(g, x, y + 0.05, 0.34, 0.22, 0.8, 0xc7ccd3, surface); // base
  flat(g, x + 0.04, y + 0.1, 0.26, 0.11, 0x8b929b, 1, surface + 0.9); // keyboard
  box(g, x, y, 0.34, 0.04, 6.5, 0xb4bac2, surface + 0.5); // lid
  const screen = new PIXI.Graphics();
  container.addChild(screen);
  screens.push({ graphics: screen, x: x + 0.02, y: y + 0.04, w: 0.3, z0: surface + 1.2, z1: surface + 6.4 });
}

/** Repaint a screen: dark when idle, glowing in `color` with fake content when busy. */
export function paintScreen(ref: ScreenRef, color: number | null, phase: number) {
  const g = ref.graphics;
  g.clear();
  const quad = (u0: number, u1: number, v0: number, v1: number, fill: number, alpha = 1) => {
    const p1 = lifted(ref.x + u0, ref.y, v1);
    const p2 = lifted(ref.x + u1, ref.y, v1);
    const p3 = lifted(ref.x + u1, ref.y, v0);
    const p4 = lifted(ref.x + u0, ref.y, v0);
    g.poly([p1.x, p1.y, p2.x, p2.y, p3.x, p3.y, p4.x, p4.y]).fill({ color: fill, alpha });
  };
  const w = ref.w;
  if (color === null) {
    quad(0.03, w - 0.03, ref.z0, ref.z1, 0x111827);
    quad(0.06, w * 0.45, ref.z1 - 2, ref.z1 - 0.8, 0x334155, 0.6);
    return;
  }
  quad(0.03, w - 0.03, ref.z0, ref.z1, mix(color, 0x0b1220, 0.55));
  const height = ref.z1 - ref.z0;
  const rows = 4;
  for (let i = 0; i < rows; i += 1) {
    const v1 = ref.z1 - 1 - i * (height / rows);
    const length = 0.25 + ((Math.sin(phase * 1.7 + i * 2.1) + 1) / 2) * 0.6;
    quad(0.06, 0.06 + (w - 0.12) * length, v1 - 0.9, v1, tint(color, 0.35), 0.9);
  }
}

export type WorkstationArt = {
  desk: Pixi.Container;
  chairBack: Pixi.Graphics;
  screens: ScreenRef[];
  seat: { x: number; y: number };
  depth: number;
};

/**
 * A cubicle: fabric partition behind and to the left, a desk with a monitor or laptop,
 * small personal items, and an office chair. The person sits at `seat`, facing the desk.
 */
export function buildWorkstation(PIXI: typeof Pixi, station: OfficeWorkstation, room: OfficeRoom | undefined): WorkstationArt {
  const seed = hashString(station.key);
  const accent = colorNumber(room?.color, 0x5eead4);
  const fabric = mix(accent, 0x7d8a96, 0.68);
  const x = station.x;
  const y = station.y;
  const desk = new PIXI.Container();
  const g = new PIXI.Graphics();
  desk.addChild(g);
  const screens: ScreenRef[] = [];

  // partitions (back and left)
  box(g, x, y, 1, 0.06, 15, fabric, 0, { top: tint(fabric, 0.25) });
  box(g, x, y, 0.06, 0.95, 13, fabric, 0, { top: tint(fabric, 0.25) });
  // little pinned note on the partition
  facePoly(g, x + 0.62, y + 0.06, 0, 0.16, 9, 13, [0xfde68a, 0xbfdbfe, 0xfbcfe8][seed % 3]);

  const deskColor = seed % 5 === 0 ? 0xe5e1d8 : WOOD;
  const surface = deskFrame(g, x + 0.08, y + 0.1, 0.86, 0.5, deskColor);
  const variant = seed % 3;
  if (variant === 0) {
    drawMonitor(g, PIXI, screens, desk, x + 0.3, y + 0.14, 0.42, surface);
    flat(g, x + 0.34, y + 0.4, 0.32, 0.09, 0x3a414a, 1, surface); // keyboard
    flat(g, x + 0.72, y + 0.42, 0.06, 0.07, 0x3a414a, 1, surface); // mouse
  } else if (variant === 1) {
    drawLaptop(g, PIXI, screens, desk, x + 0.36, y + 0.2, surface);
  } else {
    drawMonitor(g, PIXI, screens, desk, x + 0.13, y + 0.14, 0.36, surface);
    drawMonitor(g, PIXI, screens, desk, x + 0.51, y + 0.14, 0.36, surface);
    flat(g, x + 0.34, y + 0.42, 0.32, 0.08, 0x3a414a, 1, surface);
  }
  // overlay layer for desk props drawn after the screens
  const props = new PIXI.Graphics();
  desk.addChild(props);
  if (seed % 4 === 0) drawVase(props, x + 0.2, y + 0.5, surface, seed);
  else if (seed % 4 === 1) drawMug(props, x + 0.82, y + 0.48, surface, [0xf8fafc, 0xef4444, 0x60a5fa][seed % 3]);
  else if (seed % 4 === 2) drawPapers(props, x + 0.12, y + 0.4, surface);
  else drawPlant(props, x + 0.86, y + 0.3, seed, 0.38);

  // chair seat + base (drawn under the person)
  const seat = { x: x + 0.5, y: y + 0.9 };
  const chairColor = [0x334155, 0x3f3f46, 0x1e3a5f, 0x4c1d95][seed % 4];
  const base = lifted(seat.x, seat.y, 0);
  g.ellipse(base.x, base.y, 7, 3).fill({ color: 0x000000, alpha: 0.18 });
  g.moveTo(base.x - 5, base.y).lineTo(base.x + 5, base.y).stroke({ color: 0x1f2937, width: 1.2 });
  g.moveTo(base.x, base.y - 1).lineTo(base.x, base.y - 6).stroke({ color: 0x4b5563, width: 1.4 });
  box(g, seat.x - 0.17, seat.y - 0.14, 0.34, 0.3, 2, chairColor, 6);

  // chair back is a separate graphic sorted in front of the person
  const chairBack = new PIXI.Graphics();
  box(chairBack, seat.x - 0.17, seat.y + 0.15, 0.34, 0.06, 9, chairColor, 7, { top: tint(chairColor, 0.15) });

  return { desk, chairBack, screens, seat, depth: x + y + 0.875 };
}

// ---------------------------------------------------------------- room objects

function drawBoard(g: Pixi.Graphics, obj: OfficeObject, kind: "white" | "screen" | "chart" | "checklist", accent: number) {
  const x = obj.x + 0.05;
  const y = obj.y + 0.08;
  const w = Math.max(obj.width - 0.1, 0.6);
  // stand legs
  box(g, x + 0.08, y, 0.05, 0.05, 6, METAL);
  box(g, x + w - 0.13, y, 0.05, 0.05, 6, METAL);
  const frame = kind === "screen" || kind === "chart" ? 0x1f2937 : 0xcbd5e1;
  box(g, x, y, w, 0.06, 18, frame, 6);
  const fy = y + 0.06;
  if (kind === "white" || kind === "checklist") {
    facePoly(g, x, fy, 0.05, w - 0.05, 7.5, 22.5, 0xf8fafc);
    const ink = [0x2563eb, 0xdc2626, 0x16a34a];
    for (let i = 0; i < 4; i += 1) {
      const v = 20.5 - i * 3.4;
      if (kind === "checklist") {
        facePoly(g, x, fy, 0.12, 0.2, v - 1.6, v, 0x16a34a);
        facePoly(g, x, fy, 0.26, 0.26 + (w - 0.45) * (0.5 + (i % 2) * 0.4), v - 1.1, v - 0.4, 0x475569);
      } else {
        facePoly(g, x, fy, 0.12, 0.12 + (w - 0.3) * (0.4 + ((i * 37) % 50) / 100), v - 1, v - 0.3, ink[i % 3]);
      }
    }
    return;
  }
  facePoly(g, x, fy, 0.05, w - 0.05, 7.5, 22.5, 0x0b1220);
  if (kind === "chart") {
    const bars = 5;
    for (let i = 0; i < bars; i += 1) {
      const u0 = 0.12 + i * ((w - 0.24) / bars);
      const hgt = 3 + ((i * 7 + obj.x) % 5) * 2.4;
      facePoly(g, x, fy, u0, u0 + (w - 0.24) / bars - 0.05, 9, 9 + hgt, i % 2 ? accent : tint(accent, 0.35));
    }
  } else {
    facePoly(g, x, fy, 0.1, w - 0.1, 17, 21, mix(accent, 0x0b1220, 0.3));
    facePoly(g, x, fy, 0.1, w * 0.55, 13, 15.5, tint(accent, 0.2), 0.8);
    facePoly(g, x, fy, 0.1, w * 0.4, 9.5, 12, tint(accent, 0.4), 0.6);
  }
}

function drawTable(g: Pixi.Graphics, obj: OfficeObject, color: number, seed: number) {
  const surface = deskFrame(g, obj.x + 0.06, obj.y + 0.1, obj.width - 0.12, obj.height - 0.2, color, 9);
  const midX = obj.x + obj.width / 2;
  const midY = obj.y + obj.height / 2;
  drawPapers(g, midX - 0.5, midY - 0.15, surface);
  drawMug(g, midX + 0.35, midY + 0.1, surface, 0xf8fafc);
  if (seed % 2 === 0) drawVase(g, obj.x + 0.3, obj.y + 0.35, surface, seed);
  // open laptop on the table
  box(g, midX - 0.1, midY - 0.25, 0.3, 0.2, 0.8, 0xc7ccd3, surface);
  box(g, midX - 0.1, midY - 0.27, 0.3, 0.04, 5.5, 0xb4bac2, surface + 0.5);
}

function drawMeetingTable(g: Pixi.Graphics, obj: OfficeObject) {
  const chair = 0x334155;
  // chairs around
  for (let i = 0; i < obj.width; i += 1) {
    box(g, obj.x + i + 0.33, obj.y - 0.25, 0.34, 0.3, 11, chair, 0);
  }
  for (let j = 0; j < obj.height; j += 1) {
    box(g, obj.x - 0.28, obj.y + j + 0.33, 0.3, 0.34, 11, chair, 0);
  }
  const surface = deskFrame(g, obj.x, obj.y, obj.width, obj.height, DARK_WOOD, 9);
  flat(g, obj.x + 0.2, obj.y + 0.2, obj.width - 0.4, obj.height - 0.4, tint(DARK_WOOD, 0.12), 1, surface);
  for (let i = 0; i < obj.width; i += 1) {
    box(g, obj.x + i + 0.35, obj.y + 0.15, 0.28, 0.18, 0.8, 0xc7ccd3, surface);
  }
  drawVase(g, obj.x + obj.width / 2, obj.y + obj.height / 2, surface, 1);
}

function drawSofa(g: Pixi.Graphics, obj: OfficeObject, accent: number) {
  const fabric = mix(accent, 0x6b7280, 0.45);
  const x = obj.x + 0.05;
  const y = obj.y + 0.1;
  const w = obj.width - 0.1;
  box(g, x, y, w, 0.75, 6, fabric);
  box(g, x, y, w, 0.2, 14, shade(fabric, 0.05)); // backrest
  box(g, x, y, 0.15, 0.75, 9, shade(fabric, 0.1)); // arms
  box(g, x + w - 0.15, y, 0.15, 0.75, 9, shade(fabric, 0.1));
  const cushions = Math.max(2, Math.round(w / 0.8));
  for (let i = 0; i < cushions; i += 1) {
    const cw = (w - 0.3) / cushions;
    box(g, x + 0.15 + i * cw + 0.02, y + 0.22, cw - 0.04, 0.5, 2, tint(fabric, 0.12), 6);
  }
  box(g, x + 0.25, y + 0.24, 0.22, 0.08, 5, 0xfbbf24, 8); // throw pillow
  // coffee table + rug in front
  flat(g, x - 0.1, y + 0.95, w + 0.2, 0.9, mix(accent, 0xf5f0e6, 0.75), 0.65);
  deskFrame(g, x + 0.35, y + 1.1, w - 0.7, 0.45, DARK_WOOD, 5);
}

function drawBookshelf(g: Pixi.Graphics, obj: OfficeObject) {
  const x = obj.x + 0.08;
  const y = obj.y + 0.05;
  const d = 0.35;
  const len = obj.height - 0.1;
  // shelf runs along +y against the west wall; contents shown on its +x face
  box(g, x, y, d, len, 26, DARK_WOOD);
  const face = x + d;
  const bookColors = [0xdc2626, 0x2563eb, 0x16a34a, 0xf59e0b, 0x7c3aed, 0xf8fafc, 0x0891b2];
  for (let shelf = 0; shelf < 3; shelf += 1) {
    const v0 = 3 + shelf * 7.6;
    let u = 0.06;
    let i = shelf * 3;
    while (u < len - 0.12) {
      const bw = 0.06 + ((i * 13) % 4) * 0.015;
      const bh = 4.5 + ((i * 7) % 3) * 0.8;
      const p1 = lifted(face, y + u, v0 + bh);
      const p2 = lifted(face, y + u + bw, v0 + bh);
      const p3 = lifted(face, y + u + bw, v0);
      const p4 = lifted(face, y + u, v0);
      g.poly([p1.x, p1.y, p2.x, p2.y, p3.x, p3.y, p4.x, p4.y]).fill({ color: bookColors[i % bookColors.length] });
      u += bw + 0.01;
      i += 1;
    }
  }
}

function drawCoffeeCorner(g: Pixi.Graphics, obj: OfficeObject) {
  const surface = 10;
  box(g, obj.x + 0.05, obj.y + 0.08, 0.9, 0.55, surface, 0xe7e2d8, 0, { top: 0x9aa3ab });
  box(g, obj.x + 0.2, obj.y + 0.12, 0.34, 0.3, 11, 0x374151, surface);
  const light = lifted(obj.x + 0.37, obj.y + 0.42, surface + 8);
  g.circle(light.x, light.y, 1.1).fill({ color: 0xef4444 });
  drawMug(g, obj.x + 0.72, obj.y + 0.45, surface, 0xf8fafc);
  drawMug(g, obj.x + 0.82, obj.y + 0.3, surface, 0xf59e0b);
}

function drawCamera(g: Pixi.Graphics, obj: OfficeObject) {
  const c = lifted(obj.x + 0.5, obj.y + 0.5, 0);
  g.moveTo(c.x, c.y - 14).lineTo(c.x - 6, c.y + 2).stroke({ color: 0x1f2937, width: 1.2 });
  g.moveTo(c.x, c.y - 14).lineTo(c.x + 6, c.y + 2).stroke({ color: 0x1f2937, width: 1.2 });
  g.moveTo(c.x, c.y - 14).lineTo(c.x, c.y + 4).stroke({ color: 0x1f2937, width: 1.2 });
  box(g, obj.x + 0.35, obj.y + 0.38, 0.3, 0.22, 6, 0x111827, 14);
  const lens = lifted(obj.x + 0.5, obj.y + 0.62, 17);
  g.circle(lens.x, lens.y, 2).fill({ color: 0x334155 }).stroke({ color: 0x94a3b8, width: 0.6 });
  const rec = lifted(obj.x + 0.6, obj.y + 0.45, 21);
  g.circle(rec.x, rec.y, 0.9).fill({ color: 0xef4444 });
}

function drawStudioLight(g: Pixi.Graphics, obj: OfficeObject) {
  const c = lifted(obj.x + 0.5, obj.y + 0.5, 0);
  g.moveTo(c.x, c.y).lineTo(c.x, c.y - 20).stroke({ color: 0x1f2937, width: 1.4 });
  g.moveTo(c.x - 5, c.y + 2).lineTo(c.x, c.y).lineTo(c.x + 5, c.y + 2).stroke({ color: 0x1f2937, width: 1.2 });
  box(g, obj.x + 0.25, obj.y + 0.45, 0.5, 0.1, 10, 0x1f2937, 18);
  const p1 = lifted(obj.x + 0.28, obj.y + 0.55, 27);
  const p2 = lifted(obj.x + 0.72, obj.y + 0.55, 27);
  const p3 = lifted(obj.x + 0.72, obj.y + 0.55, 19);
  const p4 = lifted(obj.x + 0.28, obj.y + 0.55, 19);
  g.poly([p1.x, p1.y, p2.x, p2.y, p3.x, p3.y, p4.x, p4.y]).fill({ color: 0xfff7d6 });
  g.circle(c.x, c.y - 10, 18).fill({ color: 0xfff7d6, alpha: 0.06 });
}

function drawSafe(g: Pixi.Graphics, obj: OfficeObject) {
  box(g, obj.x + 0.2, obj.y + 0.2, 0.6, 0.55, 13, 0x4b5563);
  const dial = lifted(obj.x + 0.5, obj.y + 0.75, 7);
  g.circle(dial.x, dial.y, 2.2).fill({ color: 0x9ca3af }).stroke({ color: 0x1f2937, width: 0.6 });
  facePoly(g, obj.x + 0.2, obj.y + 0.75, 0.42, 0.5, 4, 10, 0xd1d5db);
}

export type ServerLed = { graphics: Pixi.Graphics; seed: number };

function drawServerRack(g: Pixi.Graphics, PIXI: typeof Pixi, container: Pixi.Container, obj: OfficeObject, leds: ServerLed[]) {
  const x = obj.x + 0.15;
  const y = obj.y + 0.08;
  const w = 0.7;
  const d = obj.height - 0.16;
  box(g, x, y, w, d, 30, 0x111827);
  // front (+x face) with blinking LEDs
  const led = new PIXI.Graphics();
  container.addChild(led);
  for (let row = 0; row < 7; row += 1) {
    const v = 4 + row * 3.6;
    const p1 = lifted(x + w, y + 0.1, v + 2);
    const p2 = lifted(x + w, y + d - 0.1, v + 2);
    const p3 = lifted(x + w, y + d - 0.1, v);
    const p4 = lifted(x + w, y + 0.1, v);
    g.poly([p1.x, p1.y, p2.x, p2.y, p3.x, p3.y, p4.x, p4.y]).fill({ color: 0x1f2937 });
  }
  leds.push({ graphics: led, seed: obj.x * 31 + obj.y * 17 });
  (led as Pixi.Graphics & { __rack?: { x: number; y: number; w: number; d: number } }).__rack = { x, y, w, d };
}

export function paintServerLeds(ref: ServerLed, time: number) {
  const g = ref.graphics;
  const rack = (g as Pixi.Graphics & { __rack?: { x: number; y: number; w: number; d: number } }).__rack;
  if (!rack) return;
  g.clear();
  for (let row = 0; row < 7; row += 1) {
    for (let col = 0; col < 3; col += 1) {
      const on = Math.sin(time * (2 + ((row + col + ref.seed) % 5)) + row * 1.3 + col) > -0.2;
      const p = lifted(rack.x + rack.w, rack.y + 0.2 + col * 0.12, 5 + row * 3.6);
      g.circle(p.x, p.y, 0.8).fill({ color: on ? (col === 2 ? 0xfbbf24 : 0x34d399) : 0x14532d });
    }
  }
}

const BOARD_KIND: Record<string, "white" | "screen" | "chart" | "checklist"> = {
  whiteboard: "white",
  strategy_board: "white",
  qa_board: "checklist",
  checklist: "checklist",
  revenue_board: "chart",
  social_dashboard: "chart",
  display: "screen",
  screen: "screen",
  status_monitor: "screen",
  tv: "screen",
};

const TABLE_COLOR: Record<string, number> = {
  writing_table: WOOD,
  research_table: 0xd6d3cd,
  drafting_table: 0xe9e4da,
  finance_desk: DARK_WOOD,
  executive_desk: 0x4a2f1d,
  desk: WOOD,
  counter: WOOD,
};

export type ObjectArt = { container: Pixi.Container; depth: number };

export function buildObject(
  PIXI: typeof Pixi,
  obj: OfficeObject,
  room: OfficeRoom | undefined,
  leds: ServerLed[],
): ObjectArt {
  const container = new PIXI.Container();
  const g = new PIXI.Graphics();
  container.addChild(g);
  const accent = colorNumber(room?.color, 0x5eead4);
  const seed = hashString(obj.key);
  const type = obj.object_type;
  let depth = obj.x + obj.y + (obj.width + obj.height) / 2;

  if (type === "plant") {
    drawPlant(g, obj.x + 0.5, obj.y + 0.5, seed, 1.1);
  } else if (BOARD_KIND[type]) {
    drawBoard(g, obj, BOARD_KIND[type], accent);
    depth = obj.x + obj.y + obj.width / 2 + 0.1;
  } else if (type === "meeting_table") {
    drawMeetingTable(g, obj);
  } else if (type === "sofa" || type === "couch") {
    drawSofa(g, obj, accent);
  } else if (type === "bookshelf") {
    drawBookshelf(g, obj);
    depth = obj.x + obj.y + 0.4;
  } else if (type === "coffee_machine") {
    drawCoffeeCorner(g, obj);
  } else if (type === "camera") {
    drawCamera(g, obj);
  } else if (type === "studio_light") {
    drawStudioLight(g, obj);
  } else if (type === "safe" || type === "storage") {
    drawSafe(g, obj);
  } else if (type === "server_rack") {
    drawServerRack(g, PIXI, container, obj, leds);
  } else if (type === "reception_desk") {
    box(g, obj.x + 0.05, obj.y + 0.15, obj.width - 0.1, 0.7, 13, 0xe7e2d8, 0, { top: WOOD });
    facePoly(g, obj.x + 0.05, obj.y + 0.85, 0.1, obj.width - 0.2, 4, 9, accent, 0.85);
    drawVase(g, obj.x + 0.35, obj.y + 0.45, 13, seed);
    drawMug(g, obj.x + obj.width - 0.35, obj.y + 0.4, 13, 0xf8fafc);
  } else {
    drawTable(g, obj, TABLE_COLOR[type] ?? WOOD, seed);
  }
  return { container, depth };
}

// ---------------------------------------------------------------- people

export type PersonParts = {
  root: Pixi.Container;
  standing: Pixi.Container;
  seated: Pixi.Container;
  legL: Pixi.Graphics;
  legR: Pixi.Graphics;
  armL: Pixi.Graphics;
  armR: Pixi.Graphics;
  seatedArmL: Pixi.Graphics;
  seatedArmR: Pixi.Graphics;
  face: Pixi.Graphics;
  backHair: Pixi.Graphics;
  torso: Pixi.Container;
  seatedTorso: Pixi.Container;
};

export type PersonLook = {
  shirt: number;
  accent: number;
  skin: number;
  hair: number;
  pants: number;
  longHair: boolean;
};

export function personLook(appearance: {
  shirt_color?: string;
  accent_color?: string;
  skin_tone?: string;
  hair_color?: string;
  body_color?: string;
} | null, seedKey: string): PersonLook {
  const seed = hashString(seedKey);
  const pants = [0x1f2937, 0x334155, 0x3f3a36, 0x1e3a5f][seed % 4];
  return {
    shirt: colorNumber(appearance?.shirt_color, 0x2dd4bf),
    accent: colorNumber(appearance?.accent_color, 0xfbbf24),
    skin: colorNumber(appearance?.skin_tone, 0xd6a37c),
    hair: colorNumber(appearance?.hair_color, 0x3b2a20),
    pants,
    longHair: seed % 3 === 0,
  };
}

function drawHead(PIXI: typeof Pixi, look: PersonLook, yHead: number, back: boolean) {
  const head = new PIXI.Container();
  const neck = new PIXI.Graphics();
  neck.rect(-1.4, yHead + 4, 2.8, 2.5).fill({ color: shade(look.skin, 0.12) });
  const skull = new PIXI.Graphics();
  skull.circle(0, yHead, 5.4).fill({ color: look.skin }).stroke({ color: 0x1a1208, alpha: 0.3, width: 0.7 });
  const hair = new PIXI.Graphics();
  if (back) {
    hair.circle(0, yHead - 0.4, 5.6).fill({ color: look.hair });
    if (look.longHair) hair.roundRect(-5.4, yHead, 10.8, 7, 3).fill({ color: look.hair });
  } else {
    hair.ellipse(0, yHead - 3, 5.9, 3.6).fill({ color: look.hair });
    hair.rect(-5.6, yHead - 3, 1.8, 4).fill({ color: look.hair });
    hair.rect(3.8, yHead - 3, 1.8, 4).fill({ color: look.hair });
    if (look.longHair) {
      hair.roundRect(-6, yHead - 2, 2.4, 9, 1.2).fill({ color: look.hair });
      hair.roundRect(3.6, yHead - 2, 2.4, 9, 1.2).fill({ color: look.hair });
    }
  }
  head.addChild(neck, skull, hair);
  return { head, hair };
}

/** Build a small Sims-like person. Origin is at the feet (standing) / seat (seated). */
export function buildPerson(PIXI: typeof Pixi, look: PersonLook): PersonParts {
  const root = new PIXI.Container();

  // ---------- standing / walking (front view)
  const standing = new PIXI.Container();
  const shadow = new PIXI.Graphics();
  shadow.ellipse(0, 0, 7.5, 3).fill({ color: 0x000000, alpha: 0.28 });
  const legL = new PIXI.Graphics();
  legL.roundRect(-3.6, -10, 3.2, 10, 1.2).fill({ color: look.pants });
  legL.ellipse(-2, 0, 2.2, 1.2).fill({ color: 0x111111 });
  const legR = new PIXI.Graphics();
  legR.roundRect(0.4, -10, 3.2, 10, 1.2).fill({ color: look.pants });
  legR.ellipse(2, 0, 2.2, 1.2).fill({ color: 0x111111 });
  const torso = new PIXI.Container();
  const body = new PIXI.Graphics();
  body.roundRect(-5.6, -21, 11.2, 12.5, 3.5).fill({ color: look.shirt }).stroke({ color: 0x1a1208, alpha: 0.3, width: 0.7 });
  body.roundRect(-5.6, -11.5, 11.2, 3, 1.5).fill({ color: shade(look.shirt, 0.18) });
  body.moveTo(-2.2, -21).lineTo(0, -17.5).lineTo(2.2, -21).stroke({ color: look.accent, width: 1.1 });
  const armL = new PIXI.Graphics();
  armL.roundRect(-7.8, -20, 2.8, 9.5, 1.4).fill({ color: shade(look.shirt, 0.1) });
  armL.circle(-6.4, -10, 1.5).fill({ color: look.skin });
  const armR = new PIXI.Graphics();
  armR.roundRect(5, -20, 2.8, 9.5, 1.4).fill({ color: shade(look.shirt, 0.1) });
  armR.circle(6.4, -10, 1.5).fill({ color: look.skin });
  const front = drawHead(PIXI, look, -26.5, false);
  const face = new PIXI.Graphics();
  face.circle(-2, -26, 0.75).fill({ color: 0x1f160f });
  face.circle(2, -26, 0.75).fill({ color: 0x1f160f });
  face.moveTo(-1.3, -23.4).quadraticCurveTo(0, -22.6, 1.3, -23.4).stroke({ color: 0x7a3e2b, width: 0.6 });
  face.circle(-3.4, -24.4, 0.9).fill({ color: 0xf28b82, alpha: 0.35 });
  face.circle(3.4, -24.4, 0.9).fill({ color: 0xf28b82, alpha: 0.35 });
  const backHair = new PIXI.Graphics();
  backHair.circle(0, -26.9, 5.6).fill({ color: look.hair });
  backHair.visible = false;
  torso.addChild(armL, armR, body, front.head, face, backHair);
  standing.addChild(shadow, legL, legR, torso);

  // ---------- seated at a desk (back view, facing the screen)
  const seated = new PIXI.Container();
  const seatedTorso = new PIXI.Container();
  const seatedBody = new PIXI.Graphics();
  seatedBody.roundRect(-5.6, -19, 11.2, 12, 3.5).fill({ color: look.shirt }).stroke({ color: 0x1a1208, alpha: 0.3, width: 0.7 });
  seatedBody.rect(-0.4, -18, 0.8, 9).fill({ color: shade(look.shirt, 0.15) });
  const seatedArmL = new PIXI.Graphics();
  seatedArmL.roundRect(-7.6, -18, 2.8, 8, 1.4).fill({ color: shade(look.shirt, 0.1) });
  const seatedArmR = new PIXI.Graphics();
  seatedArmR.roundRect(4.8, -18, 2.8, 8, 1.4).fill({ color: shade(look.shirt, 0.1) });
  const back = drawHead(PIXI, look, -24.5, true);
  seatedTorso.addChild(seatedArmL, seatedArmR, seatedBody, back.head);
  seated.addChild(seatedTorso);
  seated.visible = false;

  root.addChild(standing, seated);
  return {
    root,
    standing,
    seated,
    legL,
    legR,
    armL,
    armR,
    seatedArmL,
    seatedArmR,
    face,
    backHair,
    torso,
    seatedTorso,
  };
}

export const STATE_BUBBLES: Record<string, string> = {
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

/** States in which a seated person types at the keyboard. */
export const TYPING_STATES = new Set([
  "WORKING",
  "RESEARCHING",
  "WRITING",
  "DESIGNING",
  "VIDEO_EDITING",
  "EDITING",
  "POSTING",
  "REVIEWING",
  "DEVELOPING",
  "RECORDING",
]);
