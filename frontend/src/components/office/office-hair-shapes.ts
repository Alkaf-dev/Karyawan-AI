// Hairstyles of the library characters, read off their reference PNGs, as data for the hair engine
// (office-hair.ts). The men share the PNGs' cut, kept neat: a smooth side-swept fringe from a
// parting on the right and a short sideburn; each varies the parting, crown volume, fringe arch
// and length, sides and nape. The women with long hair have a side parting,
// a fringe swept across the forehead and hair framing the face down to the shoulders or chest.
// Characters in a hijab have no entry. Presentation only.
import type { FringeSpec, HairSpec } from "./office-hair";

type MenVariant = {
  /** Extra crown volume. */
  crown?: number;
  /** How far down the nape the hair reaches (theta at the back). */
  nape?: number;
  /** Height of the arch over the right of the forehead (lower theta = more forehead). */
  arch?: number;
  /** Length of the fringe's left lock (theta). */
  lock?: number;
  /** Sideways sweep of the fringe strands. */
  sweep?: number;
  /** Fullness over the ears [left, right]. */
  sides?: [number, number];
  /** Where the parting sits (phi of the fringe's right edge). */
  part?: number;
};

function menCut(v: MenVariant = {}): HairSpec {
  const nape = v.nape ?? 126;
  const arch = (v.arch ?? 63) + 2;
  const lock = (v.lock ?? 88) + 6;
  const part = v.part ?? 40;
  const sweep = v.sweep ?? -14;
  const [sideL, sideR] = v.sides ?? [0.02, 0.015];
  const sides: [number, number] = [sideL * 1.5, sideR * 1.5];
  // neat side-swept fringe: one smooth sheet from the parting, a clean curved edge that comes
  // lower on the left and lifts over the right of the forehead; a short, tidy sideburn
  const fringes: FringeSpec[] = [
    { from: -96, to: part + 30, root: 26, hem: [86, lock - 4, lock - 8, arch + 4, arch, arch + 2], sweep, thickness: 0.042, lift: 0.04 },
    { from: -98, to: -62, root: 40, hem: [90], sweep: -6, thickness: 0.03, lift: 0.03, taper: 0.6 },
  ];
  return {
    kind: "men's neat side-swept cut",
    scalp: {
      // down to the temples, over the tops of the ears and to the nape, so no scalp shows below
      hairline: [60, 86, 106, 124, nape + 6, 124, 108, 90],
      base: 0.03,
      crown: 0.042 + (v.crown ?? 0) * 1.5,
      back: 0.022,
      sides,
      lean: -0.15,
    },
    fringes,
    accents: [],
  };
}

type LongVariant = {
  /** Hem height (y, head-local): about -0.3 is the shoulders, -0.42 the chest. */
  length: number;
  /** Extra length at the front locks compared to the back. */
  front?: number;
  wave?: number;
  flare?: number;
  /** Parting position (phi). */
  part?: number;
  /** How far the left sweep comes down over the cheek (theta). */
  cheek?: number;
  crown?: number;
};

function longHair(v: LongVariant): HairSpec {
  const part = v.part ?? 28;
  const cheek = v.cheek ?? 108;
  const front = v.front ?? 0.02;
  const L = v.length;
  return {
    kind: "long hair, side parting",
    scalp: {
      hairline: [52, 70, 92, 102, 108, 102, 92, 70],
      base: 0.026,
      crown: 0.03 + (v.crown ?? 0),
      back: 0.01,
      sides: [0.01, 0.01],
    },
    fringes: [
      // swept from the parting across the forehead and down the left cheek
      { from: -84, to: part, root: 22, hem: [cheek, 94, 80, 68, 56], sweep: -12, thickness: 0.034 },
      // the short side right of the parting, falling beside the face
      { from: part, to: 82, root: 22, hem: [54, 74, 98], sweep: 10, thickness: 0.028 },
    ],
    curtain: {
      open: [-74, 74],
      top: 52,
      // from the right front lock, around the back, to the left front lock
      hem: [L - front, L - front * 0.5, L + 0.02, L + 0.03, L + 0.02, L - front * 0.5, L - front],
      thickness: 0.04,
      flare: v.flare ?? 0.1,
      wave: v.wave ?? 0,
    },
    accents: [],
  };
}

/** Hairstyle per library character id. */
export const HAIR_STYLES: Record<string, HairSpec> = {
  "m-01": menCut(),
  "m-02": menCut({ crown: 0.01, arch: 60, part: 46 }),
  "m-03": menCut({ lock: 94, sweep: -18, nape: 122 }),
  "m-04": menCut({ crown: -0.006, arch: 66, sides: [0.026, 0.02] }),
  "m-05": menCut({ crown: 0.012, lock: 84, part: 34, nape: 130 }),
  "m-06": menCut({ arch: 58, sweep: -10, sides: [0.016, 0.012] }),
  "m-07": menCut({ crown: 0.016, lock: 92 }),
  "m-08": menCut({ crown: -0.004, arch: 67, part: 50, nape: 132 }),
  "m-09": menCut({ lock: 96, sweep: -20, sides: [0.024, 0.02] }),
  "m-10": menCut({ crown: 0.008, arch: 61, nape: 120 }),
  "m-11": menCut({ lock: 90, part: 36, sides: [0.022, 0.012] }),
  "m-12": menCut({ crown: -0.008, arch: 64, sweep: -10 }),
  "m-13": menCut({ crown: 0.014, lock: 86, nape: 132 }),
  "m-14": menCut({ arch: 57, part: 44, sides: [0.018, 0.022] }),
  // glasses: the fringe stops above the frames
  "m-15": menCut({ lock: 80, arch: 58, sweep: -12 }),
  "m-16": menCut({ crown: 0.018, lock: 92, nape: 124, sides: [0.026, 0.016] }),
  "m-17": menCut({ crown: 0.004, arch: 68, part: 32, sweep: -16 }),
  "m-18": menCut({ lock: 95, sides: [0.02, 0.024], nape: 134 }),
  "m-19": menCut({ crown: 0.01, arch: 62, part: 48, sweep: -20 }),
  "m-20": menCut({ crown: -0.002, lock: 88, nape: 120 }),
  "f-07": longHair({ length: -0.4, front: 0.03, wave: 0.25 }),
  "f-08": longHair({ length: -0.36, front: 0.0, cheek: 112, crown: 0.01, flare: 0.14 }),
  "f-10": longHair({ length: -0.42, front: 0.02, wave: 0.6, part: 22 }),
  "f-18": longHair({ length: -0.3, front: 0.01, wave: 0.3, cheek: 104, part: 34 }),
  "f-20": longHair({ length: -0.45, front: 0.03, wave: 0.7, cheek: 100 }),
};

/** What the hair of a character is built from, for the debug overlay. */
export function describeHair(id: string | null | undefined) {
  const spec = id ? HAIR_STYLES[id] : undefined;
  if (!spec) return { id: id ?? "-", kind: "generic (no entry)", pieces: 0, blobs: 0, source: "fallback" };
  return {
    id: id as string,
    kind: spec.kind,
    pieces: 1 + spec.fringes.length + (spec.curtain ? 1 : 0),
    blobs: spec.accents.length,
    source: `HAIR_STYLES["${id}"]`,
  };
}
