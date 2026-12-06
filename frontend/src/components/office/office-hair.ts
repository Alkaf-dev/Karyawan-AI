// Hair geometry engine for the procedural office figures. Hybrid: the volume of the hair is built
// from parametric shells laid over the skull (a scalp shell with a shaped hairline, swept fringe
// sheets, and a hanging curtain for long hair), and small blobs/teardrops add accents only (crown
// tufts, flicked ends, a lock in front of the ear). Every piece is a closed, convex-ish surface so
// the inverted-hull ink outline follows it. Head-local space: skull is the 0.2 sphere scaled by
// SKULL, +y up, +z the face, +x the viewer's right. Angles in degrees: theta from the crown
// (0) down, phi around the head from the face (0) toward +x (90) and the back (180).
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

/** Skull scale, as the head mesh in office-3d-models.ts (0.2 sphere scaled 1.04 / 0.97 / 1). */
const SKULL = new THREE.Vector3(0.208, 0.194, 0.2);
const DEG = Math.PI / 180;

// ---------------------------------------------------------------- accents (blobs and teardrops)

const unitBlob = new THREE.SphereGeometry(1, 14, 10);
/** Round at the top, drawn to a point at the bottom (-y). */
const unitTear = (() => {
  const g = new THREE.SphereGeometry(1, 14, 12);
  const position = g.attributes.position;
  for (let i = 0; i < position.count; i += 1) {
    const y = position.getY(i);
    if (y >= 0) continue;
    const taper = Math.max(0.04, 1 + y * 0.96);
    position.setX(i, position.getX(i) * taper);
    position.setZ(i, position.getZ(i) * taper);
  }
  g.computeVertexNormals();
  return g;
})();

/** [x, y, z, sx, sy, sz, rx?, rz?, tear?]: an ellipsoid, or with `tear` a teardrop pointing along -y. */
export type HairBlob = [x: number, y: number, z: number, sx: number, sy: number, sz: number, rx?: number, rz?: number, tear?: 1];

function blobPieces(blobs: HairBlob[]) {
  return blobs.map(([x, y, z, sx, sy, sz, rx = 0, rz = 0, tear]) => {
    const g = (tear ? unitTear : unitBlob).clone();
    g.applyMatrix4(
      new THREE.Matrix4().compose(
        new THREE.Vector3(x, y, z),
        new THREE.Quaternion().setFromEuler(new THREE.Euler(rx, 0, rz)),
        new THREE.Vector3(sx, sy, sz),
      ),
    );
    return g;
  });
}

function mergeAll(pieces: THREE.BufferGeometry[]) {
  const merged = mergeGeometries(pieces, false)!;
  for (const piece of pieces) piece.dispose();
  return merged;
}

/** Blobs merged into one mesh (also used for the hijab). */
export function mergeBlobs(blobs: HairBlob[]) {
  return mergeAll(blobPieces(blobs));
}

// ---------------------------------------------------------------- curves and helpers

/** Catmull-Rom through evenly spaced values, sampled at t in [0, 1]. Periodic closes the loop. */
function spline(values: readonly number[], t: number, periodic = false) {
  const n = values.length;
  if (n === 1) return values[0];
  const segments = periodic ? n : n - 1;
  const x = Math.min(Math.max(t, 0), 1) * segments;
  const i = Math.min(Math.floor(x), segments - 1);
  const f = x - i;
  const at = (k: number) => (periodic ? values[((k % n) + n) % n] : values[Math.min(Math.max(k, 0), n - 1)]);
  const p0 = at(i - 1);
  const p1 = at(i);
  const p2 = at(i + 1);
  const p3 = at(i + 2);
  return 0.5 * (2 * p1 + (-p0 + p2) * f + (2 * p0 - 5 * p1 + 4 * p2 - p3) * f * f + (-p0 + 3 * p1 - 3 * p2 + p3) * f * f * f);
}

const smooth = (a: number, b: number, x: number) => {
  const t = Math.min(Math.max((x - a) / (b - a), 0), 1);
  return t * t * (3 - 2 * t);
};

function direction(thetaDeg: number, phiDeg: number) {
  const t = thetaDeg * DEG;
  const p = phiDeg * DEG;
  return new THREE.Vector3(Math.sin(t) * Math.sin(p), Math.cos(t), Math.sin(t) * Math.cos(p));
}

/** Distance from the head centre to the skull surface along a unit direction. */
function skullRadius(d: THREE.Vector3) {
  return 1 / Math.sqrt((d.x / SKULL.x) ** 2 + (d.y / SKULL.y) ** 2 + (d.z / SKULL.z) ** 2);
}

/** A point `offset` above the skull in direction (theta, phi). */
function onSkull(theta: number, phi: number, offset: number) {
  const d = direction(theta, phi);
  return d.multiplyScalar(skullRadius(d) + offset);
}

/**
 * A closed shell over a (u, v) grid: an outer surface, an inner one, and rims joining their edges.
 * `sample` gives both points; where they meet (zero thickness) the edge reads as a rounded lip.
 */
function shell(nu: number, nv: number, sample: (u: number, v: number) => { inner: THREE.Vector3; outer: THREE.Vector3 }, closedU = false) {
  const columns = nu + 1;
  const rows = nv + 1;
  const outer: THREE.Vector3[] = [];
  const inner: THREE.Vector3[] = [];
  for (let j = 0; j < rows; j += 1) {
    for (let i = 0; i < columns; i += 1) {
      const p = sample(closedU && i === nu ? 0 : i / nu, j / nv);
      outer.push(p.outer);
      inner.push(p.inner);
    }
  }
  const positions: number[] = [];
  for (const p of outer) positions.push(p.x, p.y, p.z);
  for (const p of inner) positions.push(p.x, p.y, p.z);
  const count = outer.length;
  const index: number[] = [];
  const at = (i: number, j: number) => j * columns + i;
  // orientation: the outer surface's normal must point away from the inner one
  const mi = Math.floor(nu / 2);
  const mj = Math.floor(nv / 2);
  const a = outer[at(mi, mj)];
  const n = new THREE.Vector3()
    .subVectors(outer[at(mi + 1, mj)], a)
    .cross(new THREE.Vector3().subVectors(outer[at(mi, mj + 1)], a));
  const flip = n.dot(new THREE.Vector3().subVectors(a, inner[at(mi, mj)])) < 0;
  const quad = (p00: number, p10: number, p01: number, p11: number, reverse: boolean) => {
    if (reverse) index.push(p00, p01, p10, p10, p01, p11);
    else index.push(p00, p10, p01, p10, p11, p01);
  };
  for (let j = 0; j < nv; j += 1) {
    for (let i = 0; i < nu; i += 1) {
      quad(at(i, j), at(i + 1, j), at(i, j + 1), at(i + 1, j + 1), flip);
      quad(count + at(i, j), count + at(i + 1, j), count + at(i, j + 1), count + at(i + 1, j + 1), !flip);
    }
  }
  // rims: outer edge to inner edge
  const rim = (cells: [number, number][], reverse: boolean) => {
    for (let k = 0; k < cells.length - 1; k += 1) {
      const p = at(...cells[k]);
      const q = at(...cells[k + 1]);
      quad(p, q, count + p, count + q, reverse);
    }
  };
  const row = (j: number) => Array.from({ length: columns }, (_, i) => [i, j] as [number, number]);
  const column = (i: number) => Array.from({ length: rows }, (_, j) => [i, j] as [number, number]);
  rim(row(0), !flip);
  rim(row(nv), flip);
  if (!closedU) {
    rim(column(0), flip);
    rim(column(nu), !flip);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(new Array((positions.length / 3) * 2).fill(0), 2));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  return geometry;
}

// ---------------------------------------------------------------- pieces

/**
 * Scalp shell. `hairline` is how far down (theta) the hair reaches at phi = 0, 45, 90 ... 315:
 * front, front-right, right, back-right, back, back-left, left, front-left. Thickness is `base`
 * everywhere plus `crown` on top, `back` behind and `sides` [left, right] over the ears; it rolls
 * to nothing in the last stretch above the hairline, a rounded edge sinking into the skull.
 */
export type ScalpSpec = {
  hairline: [number, number, number, number, number, number, number, number];
  base: number;
  crown: number;
  back?: number;
  sides?: [number, number];
  /** Lean the crown volume toward +x (positive) or -x. */
  lean?: number;
};

function scalp(spec: ScalpSpec) {
  return shell(
    40,
    16,
    (u, v) => {
      const phi = u * 360;
      const limit = spline(spec.hairline, u, true);
      const theta = v * limit;
      const d = direction(theta, phi);
      const top = Math.max(0, d.y);
      const behind = Math.max(0, -d.z);
      const side = d.x < 0 ? (spec.sides?.[0] ?? 0) * -d.x : (spec.sides?.[1] ?? 0) * d.x;
      const lean = 1 + (spec.lean ?? 0) * d.x;
      const thickness = (spec.base + spec.crown * top * top * lean + (spec.back ?? 0) * behind * top + side * (1 - top)) * (1 - smooth(0.82, 1, v));
      return { inner: onSkull(theta, phi, -0.004), outer: onSkull(theta, phi, -0.004 + thickness) };
    },
    true,
  );
}

/**
 * A fringe sheet swept over the forehead: strands start at `root` (theta) across phi `from`..`to`
 * and fall to the hem, a Catmull-Rom curve through `hem` (theta at evenly spaced points across the
 * width); a dip in the hem is a rounded lock. `sweep` turns the strands sideways (degrees of phi
 * by the tip; negative sweeps toward -x). Thickness bulges in the middle and rounds off at the hem
 * and the sides.
 */
export type FringeSpec = {
  from: number;
  to: number;
  root: number;
  hem: number[];
  sweep: number;
  thickness: number;
  lift?: number;
  /** 0..1: narrows the sheet toward the hem, so it ends in a rounded point: a lock of hair. */
  taper?: number;
};

function fringe(spec: FringeSpec) {
  return shell(28, 12, (u, v) => {
    const hem = spline(spec.hem, u);
    const theta = spec.root + (hem - spec.root) * v;
    // strands curve: most of the sweep happens near the root, as hair combed over
    const centre = (spec.from + spec.to) / 2;
    const narrow = 1 - (spec.taper ?? 0) * Math.pow(v, 1.4);
    const phi = centre + (spec.to - spec.from) * (u - 0.5) * narrow + spec.sweep * Math.sin((v * Math.PI) / 2);
    // sits on the scalp at the root, settles onto the forehead toward the tips
    const base = (spec.lift ?? 0.03) * (1 - v) + 0.003;
    const thickness = spec.thickness * Math.sqrt(Math.sin(Math.PI * Math.min(1, 0.15 + v * 0.85))) * Math.pow(Math.sin(Math.PI * u), 0.35);
    return { inner: onSkull(theta, phi, base), outer: onSkull(theta, phi, base + thickness) };
  });
}

/**
 * Long hair hanging around the back and sides: it starts on the scalp at `top` (theta), hugs the
 * skull, then falls straight, flaring out over the shoulders, to the hem (`hem`: y at evenly
 * spaced points from the right front edge, around the back, to the left front edge). `open` is the
 * face opening [left, right] in phi. `wave` ripples the surface and the hem.
 */
export type CurtainSpec = {
  open: [number, number];
  top: number;
  hem: number[];
  thickness: number;
  flare: number;
  wave?: number;
};

function curtain(spec: CurtainSpec) {
  const [left, right] = spec.open;
  const span = 360 - (right - left);
  const wave = spec.wave ?? 0;
  return shell(40, 22, (u, v) => {
    const phi = right + span * u;
    const top = onSkull(spec.top, phi, 0.0);
    const hem = spline(spec.hem, u) + wave * 0.03 * Math.sin(u * Math.PI * 7);
    const y = top.y + (hem - top.y) * v;
    // hug the skull while beside it, then hang and flare out over the shoulders
    const d = direction(90, phi);
    const skullR = skullRadius(d) * 1.02;
    const hug = y > -SKULL.y ? Math.sqrt(Math.max(0, 1 - (y / SKULL.y) ** 2)) * skullR : 0;
    const hang = 0.185 + spec.flare * Math.max(0, -y - 0.12);
    const k = 0.04;
    const radius = 0.5 * (hug + hang + Math.sqrt((hug - hang) ** 2 + k * k)) + wave * 0.012 * Math.sin(u * Math.PI * 9 + v * 4);
    const edge = Math.pow(Math.sin(Math.PI * u), 0.25);
    const thickness = spec.thickness * Math.sqrt(Math.sin(Math.PI * Math.min(1, 0.08 + v * 0.92))) * edge;
    // behind the head the hair lies a little flatter against the back
    const flat = d.z < 0 && y < -0.1 ? 0.9 : 1;
    const inner = new THREE.Vector3(d.x * radius, y, d.z * radius * flat);
    const outer = new THREE.Vector3(d.x * (radius + thickness), y - thickness * 0.2 * v, d.z * (radius + thickness) * flat);
    return { inner, outer };
  });
}

// ---------------------------------------------------------------- a full hairstyle

export type HairSpec = {
  /** What the style is, for the debug overlay. */
  kind: string;
  scalp: ScalpSpec;
  fringes: FringeSpec[];
  curtain?: CurtainSpec;
  /** Small accents only: tufts, tips, flicks. */
  accents: HairBlob[];
};

export function buildHair(spec: HairSpec) {
  return mergeAll([scalp(spec.scalp), ...spec.fringes.map(fringe), ...(spec.curtain ? [curtain(spec.curtain)] : []), ...blobPieces(spec.accents)]);
}
