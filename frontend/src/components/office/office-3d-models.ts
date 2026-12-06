// Procedural low-poly models for the 3D office: soft, toy-like furniture and people in a bright
// palette. Static pieces are collected into a StaticBatch and merged per material so a whole
// floor renders in a handful of draw calls.
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import { buildHair, mergeBlobs, type HairBlob } from "./office-hair";
import { HAIR_STYLES } from "./office-hair-shapes";
import { FEMALE_HAIR, MALE_HAIR, type CharacterLook, type HairStyle } from "@/lib/office-character-looks";
import type { OfficeObject, OfficeRoom } from "@/lib/office-types";

export const WALL_HEIGHT = 2.3;
export const GLASS_HEIGHT = 1.1;
export const DESK_HEIGHT = 0.52;
export const SEAT_HEIGHT = 0.36;

export function hashString(value: string) {
  let hash = 2166136261;
  for (let i = 0; i < value.length; i += 1) {
    hash ^= value.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return Math.abs(hash);
}

export function parseColor(value: string | null | undefined, fallback: number) {
  if (!value) return fallback;
  const parsed = Number.parseInt(value.replace("#", ""), 16);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export function mixColor(a: number, b: number, t: number) {
  return new THREE.Color(a).lerp(new THREE.Color(b), t).getHex();
}

// ---------------------------------------------------------------- materials

const materialCache = new Map<string, THREE.Material>();

export function mat(color: number, options: { roughness?: number; metalness?: number; emissive?: number; transparent?: number } = {}) {
  const key = `${color}|${options.roughness ?? 0.7}|${options.metalness ?? 0}|${options.emissive ?? -1}|${options.transparent ?? 1}`;
  let material = materialCache.get(key);
  if (!material) {
    const standard = new THREE.MeshStandardMaterial({
      color,
      roughness: options.roughness ?? 0.7,
      metalness: options.metalness ?? 0,
    });
    if (options.emissive !== undefined) {
      standard.emissive = new THREE.Color(options.emissive);
      standard.emissiveIntensity = 0.9;
    }
    if (options.transparent !== undefined && options.transparent < 1) {
      standard.transparent = true;
      standard.opacity = options.transparent;
      standard.depthWrite = false;
    }
    material = standard;
    materialCache.set(key, material);
  }
  return material;
}

export function disposeMaterialCache() {
  for (const material of materialCache.values()) material.dispose();
  materialCache.clear();
  for (const texture of textureCache.values()) texture.dispose();
  textureCache.clear();
  toonGradient?.dispose();
  toonGradient = null;
}

const textureCache = new Map<string, THREE.Texture>();

function canvasTexture(key: string, draw: (ctx: CanvasRenderingContext2D, size: number) => void) {
  let texture = textureCache.get(key);
  if (!texture) {
    const size = 256;
    const canvas = document.createElement("canvas");
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext("2d")!;
    draw(ctx, size);
    texture = new THREE.CanvasTexture(canvas);
    texture.wrapS = THREE.RepeatWrapping;
    texture.wrapT = THREE.RepeatWrapping;
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = 4;
    textureCache.set(key, texture);
  }
  return texture;
}

export function woodTexture() {
  return canvasTexture("wood", (ctx, size) => {
    const planks = 6;
    for (let i = 0; i < planks; i += 1) {
      const tones = ["#d9b991", "#d2b086", "#dfc29c", "#cfa97c"];
      ctx.fillStyle = tones[i % tones.length];
      ctx.fillRect(0, (i * size) / planks, size, size / planks);
      ctx.fillStyle = "rgba(90,60,30,0.08)";
      for (let g = 0; g < 14; g += 1) {
        ctx.fillRect(Math.random() * size, (i * size) / planks + Math.random() * (size / planks), 30 + Math.random() * 60, 1);
      }
      ctx.fillStyle = "rgba(80,55,30,0.35)";
      ctx.fillRect(0, (i * size) / planks, size, 1.5);
      const joint = ((i * 97) % size) | 0;
      ctx.fillRect(joint, (i * size) / planks, 1.5, size / planks);
    }
  });
}

export function carpetTexture(hex: number) {
  return canvasTexture(`carpet-${hex}`, (ctx, size) => {
    ctx.fillStyle = `#${hex.toString(16).padStart(6, "0")}`;
    ctx.fillRect(0, 0, size, size);
    for (let i = 0; i < 2600; i += 1) {
      ctx.fillStyle = Math.random() > 0.5 ? "rgba(255,255,255,0.05)" : "rgba(0,0,0,0.05)";
      ctx.fillRect(Math.random() * size, Math.random() * size, 2, 2);
    }
  });
}

export function tileTexture() {
  return canvasTexture("tile", (ctx, size) => {
    ctx.fillStyle = "#f2eee6";
    ctx.fillRect(0, 0, size, size);
    ctx.strokeStyle = "rgba(120,120,120,0.18)";
    ctx.lineWidth = 2;
    ctx.strokeRect(1, 1, size - 2, size - 2);
  });
}

// ---------------------------------------------------------------- static batching

type Piece = { geometry: THREE.BufferGeometry; material: THREE.Material; matrix: THREE.Matrix4; shadow: boolean };

export class StaticBatch {
  private pieces: Piece[] = [];

  add(geometry: THREE.BufferGeometry, material: THREE.Material, x: number, y: number, z: number, options: { ry?: number; rx?: number; rz?: number; shadow?: boolean } = {}) {
    const matrix = new THREE.Matrix4().compose(
      new THREE.Vector3(x, y, z),
      new THREE.Quaternion().setFromEuler(new THREE.Euler(options.rx ?? 0, options.ry ?? 0, options.rz ?? 0)),
      new THREE.Vector3(1, 1, 1),
    );
    this.pieces.push({ geometry, material, matrix, shadow: options.shadow ?? true });
  }

  /** Box sitting on `y` (bottom face at y). */
  box(w: number, h: number, d: number, material: THREE.Material, x: number, y: number, z: number, options: { ry?: number; round?: number; shadow?: boolean } = {}) {
    const geometry =
      options.round && options.round > 0
        ? new RoundedBoxGeometry(w, h, d, 2, Math.min(options.round, Math.min(w, h, d) / 2 - 0.001))
        : new THREE.BoxGeometry(w, h, d);
    this.add(geometry, material, x, y + h / 2, z, { ry: options.ry, shadow: options.shadow });
  }

  cylinder(rTop: number, rBottom: number, h: number, material: THREE.Material, x: number, y: number, z: number, segments = 14) {
    this.add(new THREE.CylinderGeometry(rTop, rBottom, h, segments), material, x, y + h / 2, z);
  }

  sphere(r: number, material: THREE.Material, x: number, y: number, z: number, detail = 1) {
    this.add(new THREE.IcosahedronGeometry(r, detail), material, x, y, z);
  }

  build(group: THREE.Object3D) {
    const byMaterial = new Map<THREE.Material, { cast: THREE.BufferGeometry[]; flat: THREE.BufferGeometry[] }>();
    for (const piece of this.pieces) {
      const geometry = piece.geometry.index ? piece.geometry.toNonIndexed() : piece.geometry.clone();
      geometry.applyMatrix4(piece.matrix);
      for (const name of Object.keys(geometry.attributes)) {
        if (name !== "position" && name !== "normal") geometry.deleteAttribute(name);
      }
      let entry = byMaterial.get(piece.material);
      if (!entry) {
        entry = { cast: [], flat: [] };
        byMaterial.set(piece.material, entry);
      }
      (piece.shadow ? entry.cast : entry.flat).push(geometry);
      piece.geometry.dispose();
    }
    for (const [material, entry] of byMaterial) {
      for (const [list, cast] of [
        [entry.cast, true],
        [entry.flat, false],
      ] as const) {
        if (list.length === 0) continue;
        const merged = mergeGeometries(list, false);
        list.forEach((geometry) => geometry.dispose());
        if (!merged) continue;
        const mesh = new THREE.Mesh(merged, material);
        const transparent = (material as THREE.MeshStandardMaterial).transparent;
        mesh.castShadow = cast && !transparent;
        mesh.receiveShadow = !transparent;
        mesh.matrixAutoUpdate = false;
        mesh.updateMatrix();
        group.add(mesh);
      }
    }
    this.pieces = [];
  }
}

// ---------------------------------------------------------------- palette

export const PALETTE = {
  white: 0xfaf9f7,
  wall: 0xf3f1ec,
  deskTop: 0xe6cfa8,
  deskLeg: 0xd2b28a,
  wood: 0xc79a6b,
  darkWood: 0x7a5236,
  black: 0x24272b,
  metal: 0x9aa3ab,
  chair: 0x2b2e33,
  frame: 0x2a2e33,
  glass: 0xd6ecf5,
  plantPot: 0xf1ede6,
  leaf: 0x4f9a5c,
  leafDark: 0x3b7d48,
  sage: 0xa8c0a2,
  screenOff: 0x1b2430,
};

// ---------------------------------------------------------------- props

export function plant(batch: StaticBatch, x: number, z: number, y: number, scale: number, seed: number) {
  const pots = [PALETTE.plantPot, 0xc4744a, 0x56707f, 0x2f3338];
  batch.cylinder(0.13 * scale, 0.1 * scale, 0.24 * scale, mat(pots[seed % pots.length], { roughness: 0.6 }), x, y, z);
  const leaf = mat(PALETTE.leaf, { roughness: 0.8 });
  const leafDark = mat(PALETTE.leafDark, { roughness: 0.8 });
  const blobs: [number, number, number, number][] = [
    [0, 0.42, 0, 0.17],
    [0.1, 0.34, 0.05, 0.13],
    [-0.09, 0.36, -0.04, 0.13],
    [0.03, 0.52, -0.06, 0.11],
    [-0.05, 0.3, 0.09, 0.11],
  ];
  blobs.forEach(([dx, dy, dz, r], i) => {
    batch.sphere(r * scale, i % 2 ? leafDark : leaf, x + dx * scale, y + dy * scale, z + dz * scale, 0);
  });
}

function mug(batch: StaticBatch, x: number, z: number, y: number, color: number) {
  batch.cylinder(0.035, 0.032, 0.08, mat(color, { roughness: 0.4 }), x, y, z, 10);
}

function vase(batch: StaticBatch, x: number, z: number, y: number, seed: number) {
  const colors = [0x9cc4e4, 0xf3b6c8, 0xf5dd8f];
  batch.cylinder(0.035, 0.05, 0.14, mat(colors[seed % 3], { roughness: 0.3 }), x, y, z, 10);
  batch.sphere(0.035, mat(0xe9546b), x - 0.02, y + 0.2, z, 0);
  batch.sphere(0.03, mat(0xf6c445), x + 0.03, y + 0.18, z + 0.02, 0);
  batch.sphere(0.03, mat(0xfafafa), x + 0.01, y + 0.23, z - 0.02, 0);
}

function papers(batch: StaticBatch, x: number, z: number, y: number) {
  batch.box(0.2, 0.012, 0.14, mat(0xffffff, { roughness: 0.9 }), x, y, z, { ry: 0.15 });
  batch.box(0.2, 0.012, 0.14, mat(0xeef2f6, { roughness: 0.9 }), x + 0.02, y + 0.012, z + 0.01, { ry: -0.1 });
}

/** Thin table: four legs + top. Returns surface height. */
function table(batch: StaticBatch, cx: number, cz: number, w: number, d: number, top: THREE.Material, legs: THREE.Material, height = DESK_HEIGHT) {
  const t = 0.035;
  batch.box(w, t, d, top, cx, height - t, cz, { round: 0.012 });
  const lx = w / 2 - 0.05;
  const lz = d / 2 - 0.05;
  for (const [sx, sz] of [
    [-1, -1],
    [1, -1],
    [-1, 1],
    [1, 1],
  ]) {
    batch.box(0.035, height - t, 0.035, legs, cx + sx * lx, 0, cz + sz * lz);
  }
  return height;
}

export function officeChair(batch: StaticBatch, x: number, z: number, ry: number, color = PALETTE.chair) {
  const body = mat(color, { roughness: 0.55 });
  const metal = mat(PALETTE.metal, { roughness: 0.3, metalness: 0.6 });
  // five-star base
  for (let i = 0; i < 5; i += 1) {
    const angle = (i / 5) * Math.PI * 2;
    batch.add(new THREE.BoxGeometry(0.2, 0.025, 0.035), metal, x + Math.cos(angle) * 0.1, 0.04, z + Math.sin(angle) * 0.1, { ry: -angle });
  }
  batch.cylinder(0.022, 0.022, SEAT_HEIGHT - 0.05, metal, x, 0.04, z, 8);
  batch.box(0.36, 0.06, 0.34, body, x, SEAT_HEIGHT - 0.04, z, { round: 0.03, ry });
  // backrest behind the sitter (local +z when facing -z)
  const bx = x + Math.sin(ry) * 0.17;
  const bz = z + Math.cos(ry) * 0.17;
  batch.box(0.34, 0.42, 0.05, body, bx, SEAT_HEIGHT + 0.06, bz, { round: 0.025, ry });
}

export type ScreenSlot = { position: THREE.Vector3; width: number; height: number; ry: number };

/**
 * A workstation desk for a person sitting south (+z) of it, facing -z.
 * Returns screen slots so the caller can drive their glow per employee state.
 */
/**
 * One desk on a tile. The sitter faces +z (towards the camera) so faces stay visible, as in a
 * life-sim; monitors sit on the far edge with their screens turned to the sitter.
 */
export function workstation(batch: StaticBatch, x: number, z: number, seed: number, accent: number, withDivider: boolean): ScreenSlot[] {
  const slots: ScreenSlot[] = [];
  const cx = x + 0.5;
  const cz = z + 0.6;
  const top = mat(seed % 4 === 0 ? PALETTE.wood : PALETTE.deskTop, { roughness: 0.45 });
  const legs = mat(PALETTE.deskLeg, { roughness: 0.5 });
  const surface = table(batch, cx, cz, 0.92, 0.5, top, legs);
  if (withDivider) {
    // low modesty panel along the front of the desk, under the top so faces stay visible
    batch.box(0.86, surface - 0.18, 0.03, mat(mixColor(PALETTE.sage, accent, 0.25), { roughness: 0.95 }), cx, 0.12, cz + 0.22, { round: 0.01 });
  }
  const variant = seed % 3;
  const screenBlack = mat(PALETTE.black, { roughness: 0.35 });
  const monitor = (mx: number, width: number) => {
    batch.box(0.1, 0.012, 0.08, screenBlack, mx, surface, cz + 0.12);
    batch.box(0.025, 0.14, 0.025, screenBlack, mx, surface, cz + 0.13);
    batch.box(width, 0.24, 0.025, screenBlack, mx, surface + 0.1, cz + 0.14, { round: 0.008 });
    slots.push({ position: new THREE.Vector3(mx, surface + 0.22, cz + 0.126), width: width - 0.03, height: 0.2, ry: Math.PI });
  };
  if (variant === 0) {
    monitor(cx, 0.4);
  } else if (variant === 1) {
    // laptop, lid tilted back away from the sitter
    const shell = mat(0xc9ced4, { roughness: 0.3, metalness: 0.4 });
    batch.box(0.32, 0.014, 0.22, shell, cx, surface, cz - 0.02);
    batch.add(new THREE.BoxGeometry(0.32, 0.2, 0.012), shell, cx, surface + 0.1, cz + 0.1, { rx: 0.25 });
    slots.push({ position: new THREE.Vector3(cx, surface + 0.105, cz + 0.09), width: 0.28, height: 0.16, ry: Math.PI });
  } else {
    monitor(cx - 0.2, 0.34);
    monitor(cx + 0.2, 0.34);
  }
  if (variant !== 1) {
    batch.box(0.3, 0.015, 0.1, mat(0x3a3f45, { roughness: 0.6 }), cx, surface, cz - 0.08, { round: 0.004 });
    batch.box(0.05, 0.015, 0.07, mat(0x3a3f45, { roughness: 0.6 }), cx + 0.25, surface, cz - 0.08, { round: 0.006 });
  }
  const prop = seed % 4;
  if (prop === 0) vase(batch, cx - 0.36, cz + 0.08, surface, seed);
  else if (prop === 1) mug(batch, cx + 0.38, cz - 0.05, surface, [0xffffff, 0xe24b4b, 0x5a8fd8][seed % 3]);
  else if (prop === 2) papers(batch, cx - 0.32, cz - 0.06, surface);
  else plant(batch, cx + 0.36, cz + 0.1, surface, 0.45, seed);
  officeChair(batch, cx, z + 0.08, Math.PI);
  return slots;
}

// ---------------------------------------------------------------- room equipment

function board(batch: StaticBatch, obj: OfficeObject, ox: number, oz: number, kind: "white" | "screen" | "chart" | "checklist", accent: number) {
  const w = Math.max(obj.width - 0.2, 0.7);
  const cx = ox + obj.width / 2;
  const cz = oz + 0.2;
  const metal = mat(PALETTE.metal, { roughness: 0.3, metalness: 0.6 });
  batch.box(0.04, 0.7, 0.04, metal, cx - w / 2 + 0.06, 0, cz);
  batch.box(0.04, 0.7, 0.04, metal, cx + w / 2 - 0.06, 0, cz);
  const dark = kind === "screen" || kind === "chart";
  batch.box(w, 0.62, 0.04, mat(dark ? PALETTE.black : 0xdde2e7, { roughness: 0.4 }), cx, 0.62, cz, { round: 0.01 });
  const face = cz + 0.022;
  const surface = mat(dark ? 0x0f1824 : 0xffffff, dark ? { roughness: 0.3, emissive: 0x0b1220 } : { roughness: 0.5 });
  batch.add(new THREE.PlaneGeometry(w - 0.06, 0.56), surface, cx, 0.93, face, { shadow: false });
  if (kind === "chart") {
    for (let i = 0; i < 5; i += 1) {
      const h = 0.12 + ((i * 7 + obj.x) % 5) * 0.07;
      batch.add(new THREE.PlaneGeometry((w - 0.2) / 6, h), mat(accent, { emissive: accent }), cx - (w - 0.2) / 2 + (i + 0.5) * ((w - 0.2) / 5), 0.7 + h / 2, face + 0.002, { shadow: false });
    }
  } else if (kind === "screen") {
    batch.add(new THREE.PlaneGeometry(w * 0.6, 0.06), mat(accent, { emissive: accent }), cx - w * 0.12, 1.08, face + 0.002, { shadow: false });
    batch.add(new THREE.PlaneGeometry(w * 0.4, 0.04), mat(0x94a3b8, { emissive: 0x334155 }), cx - w * 0.22, 0.97, face + 0.002, { shadow: false });
    batch.add(new THREE.PlaneGeometry(w * 0.5, 0.04), mat(0x94a3b8, { emissive: 0x334155 }), cx - w * 0.17, 0.9, face + 0.002, { shadow: false });
  } else {
    const inks = [0x2563eb, 0xdc2626, 0x16a34a, 0x334155];
    for (let i = 0; i < 4; i += 1) {
      const len = (w - 0.3) * (0.45 + ((i * 37) % 50) / 100);
      const color = kind === "checklist" ? 0x475569 : inks[i];
      batch.add(new THREE.PlaneGeometry(len, 0.025), mat(color), cx - (w - 0.3) / 2 + len / 2 + (kind === "checklist" ? 0.08 : 0), 1.12 - i * 0.1, face + 0.002, { shadow: false });
      if (kind === "checklist") batch.add(new THREE.PlaneGeometry(0.05, 0.05), mat(0x16a34a), cx - (w - 0.3) / 2, 1.12 - i * 0.1, face + 0.002, { shadow: false });
    }
  }
}

function sofa(batch: StaticBatch, obj: OfficeObject, ox: number, oz: number, accent: number) {
  const fabric = mat(mixColor(0x7f9c8c, accent, 0.2), { roughness: 0.95 });
  const w = obj.width - 0.15;
  const cx = ox + obj.width / 2;
  const cz = oz + 0.45;
  batch.box(w, 0.22, 0.7, fabric, cx, 0.05, cz, { round: 0.06 });
  batch.box(w, 0.5, 0.18, fabric, cx, 0.05, cz - 0.27, { round: 0.07 });
  batch.box(0.16, 0.36, 0.7, fabric, cx - w / 2 + 0.08, 0.05, cz, { round: 0.06 });
  batch.box(0.16, 0.36, 0.7, fabric, cx + w / 2 - 0.08, 0.05, cz, { round: 0.06 });
  const cushion = mat(mixColor(0x92b0a0, accent, 0.15), { roughness: 0.95 });
  const count = Math.max(2, Math.round(w / 0.8));
  const cw = (w - 0.32) / count;
  for (let i = 0; i < count; i += 1) {
    batch.box(cw - 0.03, 0.1, 0.5, cushion, cx - w / 2 + 0.16 + cw * (i + 0.5), 0.27, cz + 0.05, { round: 0.04 });
  }
  batch.box(0.22, 0.2, 0.08, mat(0xf2c14e, { roughness: 0.95 }), cx - w / 2 + 0.36, 0.36, cz - 0.12, { round: 0.04, ry: 0.2 });
  // rug and round coffee table
  batch.box(w + 0.4, 0.01, 1.2, mat(0xe9e2d4, { roughness: 1 }), cx, 0, cz + 1.0, { shadow: false });
  batch.cylinder(0.34, 0.34, 0.03, mat(PALETTE.wood, { roughness: 0.4 }), cx, 0.3, cz + 1.0, 24);
  batch.cylinder(0.04, 0.06, 0.3, mat(PALETTE.black), cx, 0, cz + 1.0, 10);
  mug(batch, cx + 0.12, cz + 0.95, 0.33, 0xffffff);
}

function bookshelf(batch: StaticBatch, obj: OfficeObject, ox: number, oz: number) {
  const len = obj.height - 0.1;
  const cx = ox + 0.25;
  const cz = oz + obj.height / 2;
  const wood = mat(PALETTE.darkWood, { roughness: 0.6 });
  batch.box(0.4, 1.5, len, wood, cx, 0, cz);
  const colors = [0xd94848, 0x3b6fd4, 0x3f9b5f, 0xe8a33d, 0x7c5cc4, 0xf5f5f5, 0x2aa6b8];
  for (let shelf = 0; shelf < 4; shelf += 1) {
    const y = 0.12 + shelf * 0.34;
    let u = -len / 2 + 0.06;
    let i = shelf * 3;
    while (u < len / 2 - 0.1) {
      const bw = 0.05 + ((i * 13) % 4) * 0.015;
      const bh = 0.22 + ((i * 7) % 3) * 0.03;
      batch.box(0.26, bh, bw, mat(colors[i % colors.length], { roughness: 0.7 }), cx + 0.08, y, cz + u + bw / 2);
      u += bw + 0.008;
      i += 1;
    }
  }
}

function meetingTable(batch: StaticBatch, obj: OfficeObject, ox: number, oz: number) {
  const cx = ox + obj.width / 2;
  const cz = oz + obj.height / 2;
  const top = mat(PALETTE.deskTop, { roughness: 0.35 });
  batch.box(obj.width, 0.05, obj.height, top, cx, DESK_HEIGHT + 0.02, cz, { round: 0.03 });
  batch.box(obj.width * 0.6, DESK_HEIGHT + 0.02, 0.12, mat(PALETTE.black), cx, 0, cz);
  for (let i = 0; i < obj.width; i += 1) {
    officeChair(batch, ox + i + 0.5, oz - 0.35, Math.PI);
    officeChair(batch, ox + i + 0.5, oz + obj.height + 0.35, 0);
    batch.box(0.28, 0.012, 0.2, mat(0xc9ced4, { metalness: 0.4, roughness: 0.3 }), ox + i + 0.5, DESK_HEIGHT + 0.07, oz + 0.3);
  }
  vase(batch, cx, cz, DESK_HEIGHT + 0.07, 2);
}

function serverRack(batch: StaticBatch, obj: OfficeObject, ox: number, oz: number, leds: THREE.Vector3[]) {
  const d = obj.height - 0.2;
  const cx = ox + 0.45;
  const cz = oz + obj.height / 2;
  batch.box(0.6, 1.9, d, mat(0x1b1f24, { roughness: 0.5, metalness: 0.3 }), cx, 0, cz, { round: 0.02 });
  for (let row = 0; row < 9; row += 1) {
    batch.add(new THREE.PlaneGeometry(d - 0.12, 0.12), mat(0x2b3138, { roughness: 0.4 }), cx + 0.302, 0.25 + row * 0.18, cz, { ry: Math.PI / 2, shadow: false });
    for (let col = 0; col < 3; col += 1) {
      leds.push(new THREE.Vector3(cx + 0.31, 0.25 + row * 0.18, cz - d / 2 + 0.15 + col * 0.08));
    }
  }
}

function reception(batch: StaticBatch, obj: OfficeObject, ox: number, oz: number, accent: number) {
  const cx = ox + obj.width / 2;
  const cz = oz + 0.5;
  batch.box(obj.width, 0.9, 0.5, mat(0xffffff, { roughness: 0.4 }), cx, 0, cz, { round: 0.04 });
  batch.box(obj.width + 0.1, 0.05, 0.6, mat(PALETTE.wood, { roughness: 0.4 }), cx, 0.9, cz, { round: 0.02 });
  batch.add(new THREE.PlaneGeometry(obj.width * 0.8, 0.12), mat(accent, { emissive: accent }), cx, 0.55, cz + 0.252, { shadow: false });
  vase(batch, cx - obj.width / 2 + 0.25, cz, 0.95, 1);
  officeChair(batch, cx, cz - 0.6, Math.PI);
}

function coffeeCorner(batch: StaticBatch, obj: OfficeObject, ox: number, oz: number) {
  const cx = ox + obj.width / 2;
  const cz = oz + 0.35;
  batch.box(0.95, 0.85, 0.55, mat(0xffffff, { roughness: 0.5 }), cx, 0, cz, { round: 0.02 });
  batch.box(1.0, 0.04, 0.6, mat(0x8d969e, { roughness: 0.3 }), cx, 0.85, cz);
  batch.box(0.3, 0.38, 0.3, mat(0x30353b, { roughness: 0.35, metalness: 0.4 }), cx - 0.18, 0.89, cz - 0.05, { round: 0.03 });
  batch.sphere(0.018, mat(0xef4444, { emissive: 0xef4444 }), cx - 0.18, 1.18, cz + 0.11, 0);
  mug(batch, cx + 0.15, cz + 0.08, 0.89, 0xffffff);
  mug(batch, cx + 0.3, cz - 0.05, 0.89, 0xf59e0b);
}

function camera(batch: StaticBatch, ox: number, oz: number) {
  const cx = ox + 0.5;
  const cz = oz + 0.5;
  const black = mat(PALETTE.black, { roughness: 0.4 });
  for (let i = 0; i < 3; i += 1) {
    const angle = (i / 3) * Math.PI * 2;
    batch.add(new THREE.CylinderGeometry(0.012, 0.012, 0.95, 6), black, cx + Math.cos(angle) * 0.13, 0.46, cz + Math.sin(angle) * 0.13, { rx: Math.sin(angle) * 0.25, rz: -Math.cos(angle) * 0.25 });
  }
  batch.box(0.26, 0.17, 0.16, black, cx, 0.92, cz, { round: 0.02 });
  batch.add(new THREE.CylinderGeometry(0.05, 0.05, 0.14, 14), mat(0x111111, { roughness: 0.2 }), cx, 1.0, cz + 0.13, { rx: Math.PI / 2 });
}

function studioLight(batch: StaticBatch, ox: number, oz: number) {
  const cx = ox + 0.5;
  const cz = oz + 0.5;
  batch.cylinder(0.015, 0.015, 1.4, mat(PALETTE.black), cx, 0, cz, 6);
  batch.cylinder(0.18, 0.18, 0.02, mat(PALETTE.black), cx, 0, cz, 12);
  batch.box(0.5, 0.4, 0.1, mat(PALETTE.black), cx, 1.25, cz + 0.05);
  batch.add(new THREE.PlaneGeometry(0.44, 0.34), mat(0xfff6da, { emissive: 0xfff3c4 }), cx, 1.45, cz + 0.101, { shadow: false });
}

function safe(batch: StaticBatch, ox: number, oz: number) {
  const cx = ox + 0.5;
  const cz = oz + 0.5;
  batch.box(0.6, 0.7, 0.55, mat(0x59616b, { roughness: 0.35, metalness: 0.5 }), cx, 0, cz, { round: 0.03 });
  batch.add(new THREE.CylinderGeometry(0.07, 0.07, 0.03, 18), mat(0xc0c6cc, { metalness: 0.8, roughness: 0.2 }), cx, 0.38, cz + 0.29, { rx: Math.PI / 2 });
}

function deskTable(batch: StaticBatch, obj: OfficeObject, ox: number, oz: number, type: string, seed: number) {
  const tops: Record<string, number> = {
    executive_desk: 0x5a3a25,
    finance_desk: PALETTE.darkWood,
    writing_table: PALETTE.wood,
    research_table: PALETTE.deskTop,
    drafting_table: PALETTE.deskTop,
  };
  const cx = ox + obj.width / 2;
  const cz = oz + obj.height / 2;
  const surface = table(batch, cx, cz, obj.width - 0.15, Math.max(obj.height - 0.25, 0.6), mat(tops[type] ?? PALETTE.deskTop, { roughness: 0.4 }), mat(PALETTE.black, { roughness: 0.4 }));
  papers(batch, cx - 0.3, cz, surface);
  mug(batch, cx + 0.4, cz + 0.1, surface, 0xffffff);
  batch.box(0.3, 0.012, 0.2, mat(0xc9ced4, { metalness: 0.4, roughness: 0.3 }), cx + 0.05, surface, cz - 0.05);
  if (seed % 2 === 0) vase(batch, cx - obj.width / 2 + 0.25, cz - 0.15, surface, seed);
  officeChair(batch, cx, oz + obj.height + 0.2, 0);
}

const BOARDS: Record<string, "white" | "screen" | "chart" | "checklist"> = {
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

/** Draw one backend room object at layout origin (ox, oz). */
export function roomObject(batch: StaticBatch, obj: OfficeObject, ox: number, oz: number, room: OfficeRoom | undefined, leds: THREE.Vector3[]) {
  const accent = parseColor(room?.color, 0x5eead4);
  const seed = hashString(obj.key);
  const type = obj.object_type;
  if (type === "plant") plant(batch, ox + 0.5, oz + 0.5, 0, 1.6, seed);
  else if (BOARDS[type]) board(batch, obj, ox, oz, BOARDS[type], accent);
  else if (type === "sofa" || type === "couch") sofa(batch, obj, ox, oz, accent);
  else if (type === "bookshelf") bookshelf(batch, obj, ox, oz);
  else if (type === "meeting_table") meetingTable(batch, obj, ox, oz);
  else if (type === "server_rack") serverRack(batch, obj, ox, oz, leds);
  else if (type === "reception_desk") reception(batch, obj, ox, oz, accent);
  else if (type === "coffee_machine") coffeeCorner(batch, obj, ox, oz);
  else if (type === "camera") camera(batch, ox, oz);
  else if (type === "studio_light") studioLight(batch, ox, oz);
  else if (type === "safe" || type === "storage") safe(batch, ox, oz);
  else deskTable(batch, obj, ox, oz, type, seed);
}

// ---------------------------------------------------------------- architecture

/** Glass partition along a line, with black aluminium posts and rails, leaving door gaps. */
export function glassWall(batch: StaticBatch, x0: number, z0: number, x1: number, z1: number, gaps: Set<number>) {
  const horizontal = z0 === z1;
  const length = horizontal ? x1 - x0 : z1 - z0;
  const frame = mat(0x5b636d, { roughness: 0.35, metalness: 0.55 });
  const glass = mat(PALETTE.glass, { roughness: 0.05, transparent: 0.16 });
  const ry = horizontal ? 0 : Math.PI / 2;
  const at = (u: number) => (horizontal ? { x: x0 + u, z: z0 } : { x: x0, z: z0 + u });
  // contiguous runs of panels between door gaps get one pane, one top rail and posts at the ends
  let start = 0;
  for (let i = 0; i <= length; i += 1) {
    const open = i === length || gaps.has(i);
    if (!open) continue;
    const run = i - start;
    if (run > 0) {
      const mid = at(start + run / 2);
      batch.box(run, GLASS_HEIGHT - 0.04, 0.015, glass, mid.x, 0.02, mid.z, { ry, shadow: false });
      batch.box(run, 0.025, 0.03, frame, mid.x, GLASS_HEIGHT - 0.025, mid.z, { ry });
      batch.box(run, 0.03, 0.03, frame, mid.x, 0, mid.z, { ry, shadow: false });
      for (const u of [start, i]) {
        const post = at(u);
        batch.box(0.03, GLASS_HEIGHT, 0.03, frame, post.x, 0, post.z);
      }
      // slim mullions every two tiles
      for (let u = start + 2; u < i; u += 2) {
        const post = at(u);
        batch.box(0.015, GLASS_HEIGHT, 0.015, frame, post.x, 0, post.z, { shadow: false });
      }
    }
    start = i + 1;
  }
}

/** Solid outer wall with windows along a line. */
export function outerWall(batch: StaticBatch, x0: number, z0: number, x1: number, z1: number, solid: Set<number> = new Set()) {
  const horizontal = z0 === z1;
  const length = horizontal ? x1 - x0 : z1 - z0;
  const wall = mat(PALETTE.wall, { roughness: 0.9 });
  const sill = mat(0xffffff, { roughness: 0.6 });
  const pane = mat(0xbfe2f2, { roughness: 0.05, emissive: 0x9fd2ea, transparent: 0.85 });
  const t = 0.16;
  for (let i = 0; i < length; i += 1) {
    const cx = horizontal ? x0 + i + 0.5 : x0 - t / 2;
    const cz = horizontal ? z0 - t / 2 : z0 + i + 0.5;
    const ry = horizontal ? 0 : Math.PI / 2;
    const window = i % 3 !== 0 && !solid.has(i);
    if (!window) {
      batch.box(1, WALL_HEIGHT, t, wall, cx, 0, cz, { ry });
      continue;
    }
    batch.box(1, 0.75, t, wall, cx, 0, cz, { ry });
    batch.box(1, 0.35, t, wall, cx, WALL_HEIGHT - 0.35, cz, { ry });
    batch.box(1.0, 0.04, t + 0.06, sill, cx, 0.75, cz, { ry });
    const off = horizontal ? { x: 0, z: 0.03 } : { x: 0.03, z: 0 };
    batch.box(0.96, WALL_HEIGHT - 1.1, 0.02, pane, cx + off.x, 0.79, cz + off.z, { ry, shadow: false });
  }
}

/** Rails along a run from (x0, z0) to (x1, z1): posts, a top rail and glass between them. */
function railing(batch: StaticBatch, x0: number, z0: number, x1: number, z1: number, metal: THREE.Material, glass: THREE.Material) {
  const length = Math.hypot(x1 - x0, z1 - z0);
  const ry = Math.atan2(x1 - x0, z1 - z0);
  const cx = (x0 + x1) / 2;
  const cz = (z0 + z1) / 2;
  const posts = Math.max(1, Math.round(length / 0.8));
  for (let i = 0; i <= posts; i += 1) {
    const f = i / posts;
    batch.box(0.045, 0.9, 0.045, metal, x0 + (x1 - x0) * f, 0, z0 + (z1 - z0) * f);
  }
  batch.box(0.07, 0.05, length + 0.04, metal, cx, 0.9, cz, { ry });
  batch.box(0.02, 0.72, length, glass, cx, 0.12, cz, { ry, shadow: false });
}

/**
 * A straight flight of stairs from `zLow` (the foot, on the floor) up to `zHigh` (rising `rise`),
 * x0..x1 wide; zHigh may be on either side of zLow. Wooden treads on white risers, side panels
 * closing the flight with a wooden string on top, a glass handrail on the +x side. Static.
 */
export function staircase(batch: StaticBatch, x0: number, x1: number, zLow: number, zHigh: number, rise: number) {
  const wood = mat(0xc89b6d, { roughness: 0.55 });
  const riserMat = mat(0xf3f1ec, { roughness: 0.8 });
  const side = mat(0xf1eee8, { roughness: 0.8 });
  const metal = mat(0x4b5563, { roughness: 0.35, metalness: 0.6 });
  const glass = mat(0xbfe2f2, { roughness: 0.05, emissive: 0x9fd2ea, transparent: 0.75 });
  const d = Math.sign(zHigh - zLow) || 1;
  const run = Math.abs(zHigh - zLow);
  const steps = Math.max(4, Math.round(rise / 0.2));
  const step = rise / steps;
  const tread = run / steps;
  const width = x1 - x0;
  const cx = (x0 + x1) / 2;
  const zMid = (zLow + zHigh) / 2;
  for (let i = 0; i < steps; i += 1) {
    const z = zLow + d * i * tread;
    batch.box(width, step, 0.04, riserMat, cx, i * step, z + d * 0.02);
    batch.box(width + 0.04, 0.05, tread + 0.04, wood, cx, (i + 1) * step - 0.05, z + (d * tread) / 2);
  }
  const slope = Math.atan2(rise, run);
  const length = Math.hypot(rise, run);
  // side panels: a wedge from the floor up to the steps closes the flight on both sides
  const wedge = new THREE.Shape();
  wedge.moveTo(0, 0);
  wedge.lineTo(run, 0);
  wedge.lineTo(run, rise);
  wedge.lineTo(0, step);
  wedge.closePath();
  const panel = new THREE.ExtrudeGeometry(wedge, { depth: 0.05, bevelEnabled: false });
  // shape x along the flight, y up, extrusion toward -x (a rotation, not a mirror: faces stay outward)
  panel.applyMatrix4(new THREE.Matrix4().makeBasis(new THREE.Vector3(0, 0, 1), new THREE.Vector3(0, 1, 0), new THREE.Vector3(-1, 0, 0)));
  // turned round (about y) when the flight rises toward -z; the extrusion then runs toward +x
  const turn = d > 0 ? 0 : Math.PI;
  for (const x of d > 0 ? [x0, x1 + 0.05] : [x0 - 0.05, x1]) batch.add(panel.clone(), side, x, 0, zLow, { ry: turn });
  panel.dispose();
  // a wooden string along the top edge of each side panel
  for (const x of [x0 - 0.025, x1 + 0.025]) {
    batch.add(new THREE.BoxGeometry(0.08, 0.07, length), wood, x, rise / 2 + 0.02, zMid, { rx: -d * slope });
  }
  // handrail on the open side: posts on every few steps and a slanted rail on top
  const posts = Math.max(2, Math.round(steps / 4));
  for (let i = 0; i <= posts; i += 1) {
    const f = i / posts;
    batch.box(0.04, 0.9, 0.04, metal, x1 + 0.04, f * rise, zLow + d * (f * run + 0.1));
  }
  batch.add(new THREE.BoxGeometry(0.06, 0.05, length + 0.1), metal, x1 + 0.04, rise / 2 + 0.92, zMid + d * 0.1, { rx: -d * slope });
  batch.add(new THREE.BoxGeometry(0.02, 0.7, length), glass, x1 + 0.04, rise / 2 + 0.5, zMid + d * 0.1, { rx: -d * slope, shadow: false });
}

/**
 * Rails round the opening an upper floor has over the stairs (x0..x1, z0..z1), on every side but
 * the outer wall (-x) and `open`, the edge people step off at.
 */
export function stairwellRail(batch: StaticBatch, x0: number, x1: number, z0: number, z1: number, open: "z0" | "z1") {
  const metal = mat(0x4b5563, { roughness: 0.35, metalness: 0.6 });
  const glass = mat(0xbfe2f2, { roughness: 0.05, emissive: 0x9fd2ea, transparent: 0.75 });
  const closed = open === "z0" ? z1 + 0.05 : z0 - 0.05;
  railing(batch, 0.05, closed, x1 + 0.08, closed, metal, glass);
  railing(batch, x1 + 0.08, z0 - 0.05, x1 + 0.08, z1 + 0.05, metal, glass);
  // a lip round the closed edge of the opening
  batch.box(x1 - x0 + 0.1, 0.03, 0.08, mat(0xb8b4ac), (x0 + x1) / 2, 0, closed, { shadow: false });
}

// ---------------------------------------------------------------- people

export type PersonRig = {
  root: THREE.Group;
  body: THREE.Group;
  hips: THREE.Group;
  /** Upper body (torso, arms, head); leans forward while typing. */
  spine: THREE.Group;
  legL: THREE.Group;
  legR: THREE.Group;
  /** Knee joints: bend to sit and while stepping. */
  shinL: THREE.Group;
  shinR: THREE.Group;
  armL: THREE.Group;
  armR: THREE.Group;
  /** Elbow joints: bend to reach the keyboard. */
  foreL: THREE.Group;
  foreR: THREE.Group;
  head: THREE.Group;
  /** Skirt or coat tail hanging from the hips; folds forward when seated. */
  skirt: THREE.Object3D | null;
  /** Bags and hand-held items: shown standing and walking, put away at the desk. */
  props: THREE.Object3D[];
  /** Whether the right hand holds something (tablet, phone, coffee...). */
  holding: boolean;
  /** Whether the left hand carries a briefcase (kept down while standing). */
  carryLeft: boolean;
  hit: THREE.Mesh;
  ring: THREE.Mesh;
};

// ---- cartoon look: flat toon shading in three tones plus an ink outline (inverted hull)

let toonGradient: THREE.DataTexture | null = null;
function toonRamp() {
  if (!toonGradient) {
    toonGradient = new THREE.DataTexture(new Uint8Array([150, 150, 150, 255, 215, 215, 215, 255, 255, 255, 255, 255]), 3, 1);
    toonGradient.minFilter = THREE.NearestFilter;
    toonGradient.magFilter = THREE.NearestFilter;
    toonGradient.generateMipmaps = false;
    toonGradient.needsUpdate = true;
  }
  return toonGradient;
}

function toon(color: number, doubleSided = false) {
  const key = `toon|${color}|${doubleSided}`;
  let material = materialCache.get(key);
  if (!material) {
    material = new THREE.MeshToonMaterial({ color, gradientMap: toonRamp(), side: doubleSided ? THREE.DoubleSide : THREE.FrontSide });
    materialCache.set(key, material);
  }
  return material;
}

/** Back faces pushed out along their normals: a constant-width dark rim around each part. */
function outlineMaterial() {
  let material = materialCache.get("outline");
  if (!material) {
    const basic = new THREE.MeshBasicMaterial({ color: 0x24262d, side: THREE.BackSide });
    basic.onBeforeCompile = (shader) => {
      shader.vertexShader = shader.vertexShader.replace(
        "#include <begin_vertex>",
        "#include <begin_vertex>\n  // the basic material has no objectNormal; use the raw attribute\n  transformed += normalize(normal) * 0.011;",
      );
    };
    material = basic;
    materialCache.set("outline", material);
  }
  return material;
}

/** A toon-shaded part with its ink outline as a child, so both follow the joint it hangs on. */
function part(geometry: THREE.BufferGeometry, color: number, outline = true) {
  const mesh = new THREE.Mesh(geometry, toon(color));
  mesh.castShadow = true;
  if (outline) mesh.add(new THREE.Mesh(geometry, outlineMaterial()));
  return mesh;
}

/** Soft shirt torso: narrow shoulders, slightly fuller waist. */
function torsoGeometry() {
  const profile = [
    [0.0, 0.0],
    [0.125, 0.005],
    [0.145, 0.04],
    [0.148, 0.12],
    [0.142, 0.19],
    [0.128, 0.245],
    [0.1, 0.285],
    [0.055, 0.31],
    [0.0, 0.315],
  ].map(([r, y]) => new THREE.Vector2(r, y));
  const geometry = new THREE.LatheGeometry(profile, 24);
  geometry.scale(1, 1, 0.8);
  geometry.computeVertexNormals();
  return geometry;
}


/**
 * Chibi hair as one merged mesh, after the character library: a neat full cut for the men, long
 * straight hair or a ponytail for the women. All styles share a cap, a back shell and a heavy
 * side-swept fringe over the (faceless) forehead. `seed` picks the side of the sweep.
 */
function hairGeometry(style: Exclude<HairStyle, "hijab">, seed: number, characterId?: string) {
  const shaped = characterId ? HAIR_STYLES[characterId] : undefined;
  if (shaped) return buildHair(shaped);
  const side = seed % 2 ? 1 : -1;
  const blobs: HairBlob[] = [
    [0, 0.03, -0.01, 0.214, 0.198, 0.208],
    [0, -0.03, -0.045, 0.207, 0.19, 0.175],
    // heavy fringe swept to one side, covering the top of the (faceless) forehead
    [-0.03 * side, 0.105, 0.15, 0.165, 0.085, 0.07, 0.55, 0.32 * side],
    [0.12 * side, 0.075, 0.135, 0.075, 0.095, 0.06, 0.4, -0.25 * side],
    [-0.15 * side, 0.03, 0.12, 0.06, 0.1, 0.06, 0.2, 0.35 * side],
  ];
  if (style === "messy") {
    // neat, full men's cut: a smooth rounded crown with a little lift, and full sides
    blobs.push([0, 0.1, -0.025, 0.228, 0.15, 0.225]);
    blobs.push([-0.195, 0.01, 0.0, 0.055, 0.11, 0.1, 0, 0.1], [0.195, 0.01, 0.0, 0.055, 0.11, 0.1, 0, -0.1]);
    blobs.push([0, -0.04, -0.16, 0.17, 0.11, 0.08]);
    // one soft lift at the crown, swept to the fringe side
    blobs.push([0.03 * side, 0.2, -0.04, 0.15, 0.07, 0.16, -0.2, -0.15 * side]);
  } else if (style === "long") {
    // long straight hair: a smooth crown, a sheet down the back and a curtain over each shoulder
    blobs.push([0, 0.1, -0.025, 0.232, 0.155, 0.228]);
    blobs.push([0, -0.2, -0.12, 0.215, 0.3, 0.11]);
    for (const sx of [-1, 1]) {
      blobs.push([sx * 0.195, -0.12, 0.0, 0.06, 0.24, 0.1, 0, sx * 0.05]);
      blobs.push([sx * 0.21, -0.37, 0.0, 0.055, 0.07, 0.085, 0, sx * 0.1]);
    }
  } else {
    // ponytail: hair gathered at the back of the crown, a hair tie, a wavy tail
    blobs.push([-0.17, 0.0, 0.03, 0.04, 0.09, 0.065, 0, 0.1], [0.17, 0.0, 0.03, 0.04, 0.09, 0.065, 0, -0.1]);
    blobs.push(
      [0, 0.08, -0.215, 0.07, 0.065, 0.065],
      [0.01, -0.02, -0.265, 0.075, 0.09, 0.07],
      [-0.01, -0.14, -0.26, 0.07, 0.085, 0.065],
      [0.012, -0.25, -0.235, 0.055, 0.075, 0.055],
    );
  }
  return mergeBlobs(blobs);
}

/** Hijab, kept simple: one smooth rounded hood over the head, the face left open in front. */
function hijabGeometry() {
  return mergeBlobs([
    [0, 0.03, -0.015, 0.24, 0.24, 0.235],
    [0, -0.1, -0.04, 0.215, 0.17, 0.2],
  ]);
}

// Chibi proportions after the character library: a big round head (about a third of the height),
// jointed knees and elbows. Standing height ~1.1 with hips at 0.42, matching desks and seats.
const personGeometries = {
  thigh: new THREE.CapsuleGeometry(0.066, 0.11, 4, 10),
  shin: new THREE.CapsuleGeometry(0.06, 0.12, 4, 10),
  shoe: new RoundedBoxGeometry(0.115, 0.08, 0.19, 3, 0.035),
  sole: new RoundedBoxGeometry(0.12, 0.028, 0.195, 2, 0.012),
  torso: torsoGeometry(),
  upperArm: new THREE.CapsuleGeometry(0.044, 0.085, 4, 10),
  foreArm: new THREE.CapsuleGeometry(0.04, 0.075, 4, 10),
  hand: new THREE.SphereGeometry(0.045, 12, 10),
  neck: new THREE.CylinderGeometry(0.045, 0.05, 0.05, 10),
  head: new THREE.SphereGeometry(0.2, 30, 24),
  face: new THREE.SphereGeometry(1, 20, 16),
  ear: new THREE.SphereGeometry(0.04, 12, 10),
  collar: new RoundedBoxGeometry(0.085, 0.05, 0.022, 2, 0.008),
  placket: new THREE.BoxGeometry(0.075, 0.25, 0.01),
  lapel: new RoundedBoxGeometry(0.05, 0.2, 0.014, 2, 0.006),
  tieKnot: new RoundedBoxGeometry(0.04, 0.035, 0.02, 2, 0.008),
  tieBlade: new RoundedBoxGeometry(0.038, 0.16, 0.012, 2, 0.006),
  hood: new THREE.TorusGeometry(0.105, 0.045, 10, 20),
  drawstring: new THREE.CylinderGeometry(0.006, 0.006, 0.09, 6),
  pocket: new RoundedBoxGeometry(0.17, 0.07, 0.02, 2, 0.01),
  skirt: new THREE.CylinderGeometry(0.15, 0.2, 0.24, 20, 1),
  longSkirt: new THREE.CylinderGeometry(0.15, 0.22, 0.38, 20, 1),
  coatTail: new THREE.CylinderGeometry(0.155, 0.2, 0.26, 20, 1, true),
  drape: new THREE.CylinderGeometry(0.15, 0.235, 0.27, 24, 1),
  strap: new THREE.BoxGeometry(0.014, 0.17, 0.006),
  badge: new RoundedBoxGeometry(0.075, 0.095, 0.012, 2, 0.008),
  badgeFace: new THREE.PlaneGeometry(0.052, 0.06),
  badgeIcon: new THREE.CircleGeometry(0.012, 12),
  lens: new THREE.TorusGeometry(0.04, 0.008, 6, 20),
  bridge: new THREE.CylinderGeometry(0.005, 0.005, 0.04, 6),
  headband: new THREE.TorusGeometry(0.262, 0.02, 8, 28, Math.PI),
  earCup: new THREE.CylinderGeometry(0.062, 0.062, 0.045, 18),
  beret: new THREE.SphereGeometry(1, 22, 12),
  backpack: new RoundedBoxGeometry(0.25, 0.27, 0.11, 3, 0.04),
  shoulderStrap: new THREE.BoxGeometry(0.03, 0.26, 0.012),
  sideBag: new RoundedBoxGeometry(0.15, 0.11, 0.06, 3, 0.02),
  tote: new RoundedBoxGeometry(0.17, 0.15, 0.06, 3, 0.02),
  briefcase: new RoundedBoxGeometry(0.21, 0.15, 0.06, 3, 0.015),
  handle: new THREE.TorusGeometry(0.03, 0.007, 6, 12, Math.PI),
  tablet: new RoundedBoxGeometry(0.17, 0.12, 0.012, 2, 0.008),
  laptop: new RoundedBoxGeometry(0.22, 0.018, 0.16, 2, 0.008),
  phone: new RoundedBoxGeometry(0.042, 0.078, 0.01, 2, 0.006),
  cup: new THREE.CylinderGeometry(0.03, 0.024, 0.08, 14),
  lid: new THREE.CylinderGeometry(0.032, 0.032, 0.012, 14),
  folder: new RoundedBoxGeometry(0.13, 0.17, 0.016, 2, 0.006),
  hit: new THREE.CylinderGeometry(0.3, 0.3, 1.25, 10),
  ring: new THREE.RingGeometry(0.28, 0.34, 32),
};

const SKIN_TONE = 0xf3cfb3;

/** Build an animated 3D figure from a library character's look (see office-character-looks.ts). */
export function makePerson(look: CharacterLook, options: { female: boolean; seed: number; characterId?: string }): PersonRig {
  const { seed } = options;
  const skin = SKIN_TONE;
  const hairColor = look.hairColor ?? (options.female ? FEMALE_HAIR : MALE_HAIR);
  const outer = look.top !== "shirt";
  const inner = look.inner ?? 0xf6f7f9;
  const sleeveColor = look.top === "vest" ? inner : look.topColor;
  const collarColor = look.top === "shirt" ? look.topColor : inner;
  const props: THREE.Object3D[] = [];

  const root = new THREE.Group();
  const body = new THREE.Group();
  root.add(body);
  const hips = new THREE.Group();
  hips.position.y = 0.42;
  body.add(hips);

  // legs: hip -> thigh -> knee -> shin -> sneaker (0.2 + 0.22 = hip height)
  const makeLeg = (side: number) => {
    const leg = new THREE.Group();
    leg.position.set(side * 0.074, 0, 0);
    const thigh = part(personGeometries.thigh, look.bottomColor);
    thigh.position.y = -0.1;
    leg.add(thigh);
    const shin = new THREE.Group();
    shin.position.y = -0.2;
    const calf = part(personGeometries.shin, look.bottomColor);
    calf.position.y = -0.08;
    const shoe = part(personGeometries.shoe, 0xfbfbf9);
    shoe.position.set(0, -0.175, 0.03);
    const sole = part(personGeometries.sole, 0xd5d8de, false);
    sole.position.set(0, -0.205, 0.03);
    shin.add(calf, shoe, sole);
    leg.add(shin);
    hips.add(leg);
    return { leg, shin };
  };
  const left = makeLeg(-1);
  const right = makeLeg(1);

  // skirt or long coat tail, hinged at the hips
  let skirt: THREE.Object3D | null = null;
  if (look.bottom !== "pants" || look.top === "coat") {
    const hinge = new THREE.Group();
    hinge.position.y = 0.01;
    const geometry =
      look.top === "coat" ? personGeometries.coatTail : look.bottom === "long-skirt" ? personGeometries.longSkirt : personGeometries.skirt;
    const color = look.top === "coat" ? look.topColor : look.bottomColor;
    const cloth = part(geometry, color);
    // open-ended cloth is seen from inside too; a separate cached material keeps others single-sided
    cloth.material = toon(color, true);
    const length = (geometry.parameters as { height: number }).height;
    cloth.position.y = -length / 2;
    cloth.scale.z = 0.85;
    hinge.add(cloth);
    hips.add(hinge);
    skirt = hinge;
  }

  const spine = new THREE.Group();
  hips.add(spine);
  const torso = part(personGeometries.torso, look.topColor);
  torso.position.y = -0.03;
  spine.add(torso);
  const neck = part(personGeometries.neck, skin, false);
  neck.position.y = 0.3;
  spine.add(neck);

  // garment details on the chest
  const chestZ = 0.112;
  if (outer && look.top !== "hoodie") {
    // open front showing the shirt underneath, with lapels
    const front = part(personGeometries.placket, inner, false);
    front.position.set(0, look.top === "vest" ? 0.2 : 0.16, chestZ);
    front.scale.y = look.top === "vest" ? 0.45 : 1;
    spine.add(front);
    for (const side of [-1, 1]) {
      const lapel = part(personGeometries.lapel, look.topColor);
      lapel.position.set(side * 0.05, 0.19, chestZ + 0.006);
      lapel.rotation.set(-0.1, 0, side * 0.35);
      spine.add(lapel);
    }
  }
  if (look.top === "hoodie") {
    const hood = part(personGeometries.hood, look.topColor);
    hood.rotation.x = Math.PI / 2 - 0.35;
    hood.position.set(0, 0.29, -0.03);
    spine.add(hood);
    for (const side of [-1, 1]) {
      const cord = new THREE.Mesh(personGeometries.drawstring, toon(0xeef0f3));
      cord.position.set(side * 0.035, 0.22, chestZ + 0.008);
      spine.add(cord);
    }
    const pocket = part(personGeometries.pocket, mixColor(look.topColor, 0x000000, 0.12), false);
    pocket.position.set(0, 0.04, chestZ + 0.012);
    spine.add(pocket);
  } else if (look.hair !== "hijab") {
    for (const side of [-1, 1]) {
      const flap = part(personGeometries.collar, collarColor);
      flap.position.set(side * 0.045, 0.275, 0.075);
      flap.rotation.set(-0.5, side * 0.5, side * 0.55);
      spine.add(flap);
    }
  }
  if (look.tie !== undefined) {
    const knot = part(personGeometries.tieKnot, look.tie, false);
    knot.position.set(0, 0.262, chestZ + 0.01);
    const blade = part(personGeometries.tieBlade, look.tie, false);
    blade.position.set(0, 0.17, chestZ + 0.012);
    spine.add(knot, blade);
  }
  if (look.lanyard) {
    const strapMat = toon(0x27304a);
    for (const side of [-1, 1]) {
      const strap = new THREE.Mesh(personGeometries.strap, strapMat);
      strap.position.set(side * 0.03, 0.2, chestZ);
      strap.rotation.set(-0.12, 0, side * 0.2);
      spine.add(strap);
    }
    const badge = part(personGeometries.badge, 0x2b2f37);
    badge.position.set(0, 0.085, chestZ + 0.013);
    badge.rotation.x = -0.08;
    spine.add(badge);
    const face = new THREE.Mesh(personGeometries.badgeFace, toon(0xf3f4f6));
    face.position.set(0, 0, 0.0065);
    badge.add(face);
    const icon = new THREE.Mesh(personGeometries.badgeIcon, toon(0x4b5160));
    icon.position.set(0, 0.008, 0.007);
    badge.add(icon);
  }

  // arms: shoulder -> upper arm -> elbow -> forearm -> hand
  const makeArm = (side: number) => {
    const arm = new THREE.Group();
    arm.position.set(side * 0.145, 0.24, 0);
    arm.rotation.z = side * 0.12;
    const upper = part(personGeometries.upperArm, sleeveColor);
    upper.position.y = -0.065;
    arm.add(upper);
    const fore = new THREE.Group();
    fore.position.y = -0.135;
    const lower = part(personGeometries.foreArm, sleeveColor);
    lower.position.y = -0.055;
    const hand = part(personGeometries.hand, skin);
    hand.position.y = -0.125;
    fore.add(lower, hand);
    arm.add(fore);
    spine.add(arm);
    return { arm, fore };
  };
  const armLeft = makeArm(-1);
  const armRight = makeArm(1);

  // big round faceless head
  const head = new THREE.Group();
  // library proportions: the head is close to half the height
  head.position.y = 0.55;
  head.scale.setScalar(1.28);
  spine.add(head);
  const skull = part(personGeometries.head, skin);
  skull.scale.set(1.04, 0.97, 1);
  head.add(skull);
  if (look.hair === "hijab") {
    const cloth = look.hijab ?? 0x283252;
    head.add(part(hijabGeometry(), cloth));
    // the open face, set slightly forward of the hood
    const face = part(personGeometries.face, skin, false);
    face.scale.set(0.13, 0.155, 0.07);
    face.position.set(0, -0.01, 0.178);
    head.add(face);
    const drape = part(personGeometries.drape, cloth);
    // ends at the upper chest, as in the PNGs, so the top and lanyard show below it
    drape.scale.set(1, 0.66, 0.82);
    drape.position.set(0, 0.325 - 0.27 * 0.33, 0.0);
    spine.add(drape);
  } else {
    for (const side of [-1, 1]) {
      const ear = part(personGeometries.ear, skin);
      ear.position.set(side * 0.2, -0.03, 0.01);
      ear.scale.set(0.55, 1, 0.8);
      head.add(ear);
    }
    head.add(part(hairGeometry(look.hair, seed, options.characterId), hairColor));
  }
  if (look.glasses) {
    const frame = toon(0x23262b);
    for (const side of [-1, 1]) {
      const lens = new THREE.Mesh(personGeometries.lens, frame);
      lens.position.set(side * 0.065, -0.035, 0.19);
      head.add(lens);
    }
    const bridge = new THREE.Mesh(personGeometries.bridge, frame);
    bridge.rotation.z = Math.PI / 2;
    bridge.position.set(0, -0.03, 0.197);
    head.add(bridge);
  }
  if (look.headphones !== undefined) {
    const band = part(personGeometries.headband, look.headphones);
    band.position.y = 0.0;
    head.add(band);
    for (const side of [-1, 1]) {
      const cup = part(personGeometries.earCup, look.headphones);
      cup.rotation.z = Math.PI / 2;
      cup.position.set(side * 0.255, -0.01, 0.02);
      head.add(cup);
    }
  }
  if (look.beret !== undefined) {
    const beret = part(personGeometries.beret, look.beret);
    beret.scale.set(0.235, 0.085, 0.235);
    beret.position.set(0.02, 0.225, -0.02);
    beret.rotation.z = -0.22;
    head.add(beret);
  }

  // bags: worn when standing and walking, left aside at the desk
  if (look.carry === "backpack") {
    const pack = part(personGeometries.backpack, look.carryColor ?? 0x2b2d33);
    pack.position.set(0, 0.13, -0.17);
    spine.add(pack);
    props.push(pack);
    for (const side of [-1, 1]) {
      const strap = part(personGeometries.shoulderStrap, mixColor(look.carryColor ?? 0x2b2d33, 0x000000, 0.2), false);
      strap.position.set(side * 0.08, 0.16, chestZ + 0.004);
      spine.add(strap);
      props.push(strap);
    }
  } else if (look.carry === "shoulder-bag" || look.carry === "tote") {
    const bag = part(look.carry === "tote" ? personGeometries.tote : personGeometries.sideBag, look.carryColor ?? 0x2b2d33);
    bag.position.set(-0.2, 0.02, 0.02);
    spine.add(bag);
    const strap = part(personGeometries.shoulderStrap, mixColor(look.carryColor ?? 0x2b2d33, 0x000000, 0.25), false);
    strap.scale.y = 1.25;
    strap.position.set(0.0, 0.16, chestZ + 0.006);
    strap.rotation.z = -0.62;
    spine.add(strap);
    props.push(bag, strap);
  } else if (look.carry === "briefcase") {
    const caseMesh = part(personGeometries.briefcase, look.carryColor ?? 0x5a3d2e);
    caseMesh.position.set(0, -0.2, 0.0);
    caseMesh.rotation.y = Math.PI / 2;
    const grip = new THREE.Mesh(personGeometries.handle, toon(0x2a2522));
    grip.position.set(0, 0.075, 0);
    caseMesh.add(grip);
    armLeft.fore.add(caseMesh);
    props.push(caseMesh);
  }

  // hand-held item in the right hand
  if (look.item) {
    let item: THREE.Mesh;
    if (look.item === "coffee") {
      item = part(personGeometries.cup, 0xf4efe6);
      const lid = part(personGeometries.lid, 0x6b4a36, false);
      lid.position.y = 0.045;
      item.add(lid);
      item.position.set(0, -0.15, 0.03);
    } else if (look.item === "phone") {
      item = part(personGeometries.phone, 0x1f2227);
      item.position.set(0, -0.16, 0.035);
      item.rotation.x = -0.3;
    } else if (look.item === "laptop") {
      item = part(personGeometries.laptop, 0x5b6068);
      item.position.set(-0.04, -0.15, 0.06);
    } else if (look.item === "notes") {
      item = part(personGeometries.folder, 0x27304a);
      item.position.set(-0.03, -0.16, 0.04);
      item.rotation.x = -1.2;
    } else {
      item = part(personGeometries.tablet, 0x2b2f37);
      item.position.set(-0.04, -0.16, 0.05);
      item.rotation.x = -1.1;
    }
    armRight.fore.add(item);
    props.push(item);
  }

  const hit = new THREE.Mesh(personGeometries.hit, new THREE.MeshBasicMaterial({ visible: false }));
  hit.position.y = 0.62;
  root.add(hit);

  const ring = new THREE.Mesh(personGeometries.ring, new THREE.MeshBasicMaterial({ color: 0x14b8a6, transparent: true, opacity: 0.9 }));
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.012;
  ring.visible = false;
  root.add(ring);

  return {
    root,
    body,
    hips,
    spine,
    legL: left.leg,
    legR: right.leg,
    shinL: left.shin,
    shinR: right.shin,
    armL: armLeft.arm,
    armR: armRight.arm,
    foreL: armLeft.fore,
    foreR: armRight.fore,
    head,
    skirt,
    props,
    holding: Boolean(look.item),
    carryLeft: look.carry === "briefcase",
    hit,
    ring,
  };
}
