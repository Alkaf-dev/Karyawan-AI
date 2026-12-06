// How each library character (src/data/office-characters.json) is rebuilt as an animated 3D figure
// while it has no converted GLB model. The reference PNGs are the art; these traits were read off
// them by hand: hair or hijab and its colour, outfit, bottoms, what they carry. Keyed by the stable
// character id. Presentation only — nothing here touches agent logic.

export type HairStyle = "messy" | "long" | "ponytail" | "hijab";
export type TopKind = "shirt" | "blazer" | "hoodie" | "jacket" | "cardigan" | "vest" | "coat";
export type Carry = "backpack" | "shoulder-bag" | "briefcase" | "tote" | null;
export type HandItem = "tablet" | "laptop" | "phone" | "coffee" | "notes" | null;

export type CharacterLook = {
  hair: HairStyle;
  /** Hair colour; defaults by gender. */
  hairColor?: number;
  /** Hijab cloth colour when `hair` is "hijab". */
  hijab?: number;
  glasses?: boolean;
  headphones?: number;
  beret?: number;
  top: TopKind;
  /** Outer garment colour (or the shirt itself when `top` is "shirt"). */
  topColor: number;
  /** Shirt under an open outer garment. */
  inner?: number;
  tie?: number;
  lanyard?: boolean;
  bottom: "pants" | "skirt" | "long-skirt";
  bottomColor: number;
  carry?: Carry;
  carryColor?: number;
  item?: HandItem;
};

const WHITE = 0xf5f6f9;
const TIE = 0x222a40;
const NAVY = 0x27304d;
const BLACK = 0x25272d;
const BAG = 0x2a2b30;

export const MALE_HAIR = 0x3a3541;
export const FEMALE_HAIR = 0x3a2a24;

const HIJAB = {
  navy: 0x2c3a66,
  deepNavy: 0x1f2a48,
  black: 0x24262c,
  ink: 0x272b39,
  beige: 0xd8cbbd,
  grey: 0x5a5f6b,
  slate: 0x4b4f6b,
  taupe: 0x5a4a47,
};

export const CHARACTER_LOOKS: Record<string, CharacterLook> = {
  // ---- female
  "f-01": { hair: "hijab", hijab: HIJAB.navy, top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "f-02": { hair: "hijab", hijab: HIJAB.black, top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "f-03": { hair: "hijab", hijab: HIJAB.beige, top: "cardigan", topColor: 0xeee6d8, inner: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "notes" },
  "f-04": { hair: "hijab", hijab: HIJAB.navy, top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "f-05": { hair: "hijab", hijab: HIJAB.ink, top: "cardigan", topColor: 0xece2cf, inner: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "phone" },
  "f-06": { hair: "hijab", hijab: HIJAB.beige, top: "cardigan", topColor: 0xebe0d4, inner: WHITE, bottom: "long-skirt", bottomColor: NAVY, item: "notes" },
  "f-07": { hair: "long", hairColor: 0x2e2624, top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "f-08": { hair: "hijab", hijab: HIJAB.taupe, top: "blazer", topColor: 0xd6dae4, inner: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "f-09": { hair: "hijab", hijab: HIJAB.deepNavy, top: "blazer", topColor: 0x232c48, inner: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "f-10": { hair: "long", hairColor: 0x3a2a23, top: "shirt", topColor: 0xf1e3c8, bottom: "long-skirt", bottomColor: NAVY },
  "f-11": { hair: "hijab", hijab: HIJAB.navy, top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "f-12": { hair: "hijab", hijab: HIJAB.black, top: "shirt", topColor: WHITE, bottom: "long-skirt", bottomColor: NAVY, item: "tablet" },
  "f-13": { hair: "hijab", hijab: HIJAB.black, top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "f-14": { hair: "hijab", hijab: HIJAB.black, top: "cardigan", topColor: WHITE, inner: WHITE, lanyard: true, bottom: "pants", bottomColor: BLACK, carry: "briefcase", carryColor: BAG, item: "tablet" },
  "f-15": { hair: "hijab", hijab: HIJAB.grey, top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "f-16": { hair: "hijab", hijab: HIJAB.slate, top: "blazer", topColor: 0xe3c3c8, inner: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "f-17": { hair: "hijab", hijab: HIJAB.grey, top: "cardigan", topColor: WHITE, inner: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, carry: "briefcase", carryColor: BAG, item: "coffee" },
  "f-18": { hair: "long", hairColor: 0x4a3328, top: "blazer", topColor: 0xd9dbe8, inner: WHITE, bottom: "long-skirt", bottomColor: NAVY, item: "tablet" },
  "f-19": { hair: "hijab", hijab: HIJAB.beige, top: "cardigan", topColor: 0x8d94a3, inner: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, carry: "shoulder-bag", carryColor: 0x4a4d55, item: "tablet" },
  "f-20": { hair: "long", hairColor: 0x26211f, glasses: true, top: "blazer", topColor: 0xe6d2a8, inner: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "coffee" },
  // ---- male
  "m-01": { hair: "messy", top: "blazer", topColor: 0x26315a, inner: WHITE, tie: TIE, bottom: "pants", bottomColor: NAVY, carry: "briefcase", carryColor: BAG },
  "m-02": { hair: "messy", top: "blazer", topColor: 0x8a8e96, inner: WHITE, tie: TIE, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "m-03": { hair: "messy", top: "shirt", topColor: WHITE, tie: TIE, bottom: "pants", bottomColor: NAVY, item: "laptop" },
  "m-04": { hair: "messy", top: "shirt", topColor: 0xe8edf6, tie: TIE, bottom: "pants", bottomColor: NAVY, carry: "briefcase", carryColor: BAG, item: "laptop" },
  "m-05": { hair: "messy", top: "blazer", topColor: 0x2a3556, inner: WHITE, tie: TIE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "m-06": { hair: "messy", top: "blazer", topColor: 0xe6dccb, inner: WHITE, tie: TIE, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "m-07": { hair: "messy", top: "shirt", topColor: 0xdbe4f2, tie: TIE, lanyard: true, bottom: "pants", bottomColor: NAVY },
  "m-08": { hair: "messy", top: "jacket", topColor: 0x3e5c48, inner: WHITE, tie: TIE, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "m-09": { hair: "messy", top: "jacket", topColor: 0x5b7a4a, inner: WHITE, tie: TIE, bottom: "pants", bottomColor: 0x3a3d44, item: "coffee" },
  "m-10": { hair: "messy", top: "blazer", topColor: 0xebe3d2, inner: WHITE, tie: TIE, bottom: "pants", bottomColor: BLACK },
  "m-11": { hair: "messy", top: "blazer", topColor: 0x7f8698, inner: WHITE, tie: TIE, bottom: "pants", bottomColor: NAVY, carry: "briefcase", carryColor: BAG, item: "coffee" },
  "m-12": { hair: "messy", top: "blazer", topColor: 0xc9a57e, inner: WHITE, tie: TIE, bottom: "pants", bottomColor: BLACK, carry: "briefcase", carryColor: BAG, item: "tablet" },
  "m-13": { hair: "messy", top: "hoodie", topColor: 0x2a3560, lanyard: true, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "m-14": { hair: "messy", top: "shirt", topColor: WHITE, tie: TIE, bottom: "pants", bottomColor: NAVY, item: "tablet" },
  "m-15": { hair: "messy", glasses: true, top: "blazer", topColor: 0xc9aa82, inner: WHITE, tie: TIE, lanyard: true, bottom: "pants", bottomColor: BLACK, item: "coffee" },
  "m-16": { hair: "messy", top: "blazer", topColor: 0x9aa0aa, inner: WHITE, tie: TIE, lanyard: true, bottom: "pants", bottomColor: NAVY, carry: "briefcase", carryColor: BAG, item: "tablet" },
  "m-17": { hair: "messy", top: "shirt", topColor: 0x3f6fd0, lanyard: true, bottom: "pants", bottomColor: BLACK, item: "tablet" },
  "m-18": { hair: "messy", top: "jacket", topColor: 0x55724a, inner: 0xe9e1cc, bottom: "pants", bottomColor: NAVY, item: "coffee" },
  "m-19": { hair: "messy", top: "shirt", topColor: WHITE, tie: TIE, bottom: "pants", bottomColor: NAVY, carry: "briefcase", carryColor: BAG, item: "phone" },
  "m-20": { hair: "messy", top: "cardigan", topColor: 0xece6dc, inner: WHITE, tie: TIE, bottom: "pants", bottomColor: BLACK, item: "tablet" },
};

const FALLBACK: CharacterLook = { hair: "messy", top: "shirt", topColor: WHITE, bottom: "pants", bottomColor: NAVY };

export function lookForCharacter(id: string | null | undefined): CharacterLook {
  return (id && CHARACTER_LOOKS[id]) || FALLBACK;
}
