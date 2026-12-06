// How each library character (src/data/office-characters.json) is rebuilt as an animated 3D figure.
// The PNGs are the reference art; these traits were read off them by hand. Keyed by the stable
// character id. Presentation only — nothing here touches agent logic.

export type HairStyle = "messy" | "long" | "ponytail" | "hijab";
export type TopKind = "shirt" | "blazer" | "hoodie" | "jacket" | "cardigan" | "vest" | "coat";
export type Carry = "backpack" | "shoulder-bag" | "briefcase" | "tote" | null;
export type HandItem = "tablet" | "laptop" | "phone" | "coffee" | "notes" | null;

export type CharacterLook = {
  hair: HairStyle;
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

const WHITE = 0xf6f7f9;
const NAVY = 0x27304a;
const BLACK_PANTS = 0x23252c;
const NAVY_PANTS = 0x252c42;

export const MALE_HAIR = 0x24201f;
export const FEMALE_HAIR = 0x4a3026;

export const CHARACTER_LOOKS: Record<string, CharacterLook> = {
  // ---- female
  "f-01": { hair: "long", top: "shirt", topColor: WHITE, tie: NAVY, bottom: "pants", bottomColor: NAVY_PANTS, item: "tablet" },
  "f-02": { hair: "hijab", hijab: 0x283252, top: "shirt", topColor: WHITE, bottom: "long-skirt", bottomColor: NAVY_PANTS, item: "tablet" },
  "f-03": { hair: "ponytail", top: "cardigan", topColor: 0xd9b25a, inner: WHITE, bottom: "pants", bottomColor: NAVY_PANTS, carry: "shoulder-bag", carryColor: 0x2b2d33, item: "coffee" },
  "f-04": { hair: "long", glasses: true, top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY_PANTS, item: "notes" },
  "f-05": { hair: "long", top: "blazer", topColor: 0x8fbcae, inner: WHITE, bottom: "pants", bottomColor: BLACK_PANTS, item: "notes" },
  "f-06": { hair: "long", top: "blazer", topColor: NAVY, inner: WHITE, bottom: "pants", bottomColor: BLACK_PANTS, item: "tablet" },
  "f-07": { hair: "ponytail", top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY_PANTS, carry: "briefcase", carryColor: 0x26282d, item: "phone" },
  "f-08": { hair: "hijab", hijab: 0xd8cbbd, top: "coat", topColor: 0xd9b98c, inner: WHITE, bottom: "pants", bottomColor: BLACK_PANTS, item: "tablet" },
  "f-09": { hair: "long", headphones: 0xe9ebef, top: "hoodie", topColor: 0xc3c9d3, bottom: "pants", bottomColor: BLACK_PANTS, item: "phone" },
  "f-10": { hair: "long", top: "shirt", topColor: 0xb9d1ea, lanyard: true, bottom: "pants", bottomColor: NAVY_PANTS, carry: "shoulder-bag", carryColor: 0x5a3d2e, item: "tablet" },
  "f-11": { hair: "long", top: "shirt", topColor: WHITE, tie: NAVY, bottom: "skirt", bottomColor: NAVY_PANTS, item: "tablet" },
  "f-12": { hair: "long", top: "blazer", topColor: NAVY, inner: WHITE, tie: NAVY, bottom: "pants", bottomColor: NAVY_PANTS, item: "laptop" },
  "f-13": { hair: "long", top: "cardigan", topColor: 0xeab4c0, inner: WHITE, bottom: "pants", bottomColor: BLACK_PANTS, carry: "shoulder-bag", carryColor: NAVY, item: "phone" },
  "f-14": { hair: "long", top: "blazer", topColor: NAVY, inner: WHITE, tie: NAVY, bottom: "pants", bottomColor: NAVY_PANTS, item: "notes" },
  "f-15": { hair: "long", beret: 0xefe6d4, top: "cardigan", topColor: 0xe3cfa8, inner: WHITE, bottom: "pants", bottomColor: BLACK_PANTS, carry: "tote", carryColor: 0xe6d2ad, item: "tablet" },
  "f-16": { hair: "hijab", hijab: 0x283252, top: "shirt", topColor: 0xe9dfcf, bottom: "long-skirt", bottomColor: NAVY_PANTS, item: "tablet" },
  "f-17": { hair: "ponytail", top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: NAVY_PANTS, item: "tablet" },
  "f-18": { hair: "long", top: "blazer", topColor: NAVY, inner: WHITE, bottom: "skirt", bottomColor: NAVY_PANTS, item: "tablet" },
  "f-19": { hair: "long", top: "blazer", topColor: 0xd9bf98, inner: WHITE, bottom: "pants", bottomColor: BLACK_PANTS, carry: "shoulder-bag", carryColor: 0x5a3d2e, item: "phone" },
  "f-20": { hair: "long", top: "shirt", topColor: WHITE, bottom: "pants", bottomColor: NAVY_PANTS, carry: "shoulder-bag", carryColor: NAVY, item: "tablet" },
  // ---- male
  "m-01": { hair: "messy", top: "blazer", topColor: NAVY, inner: WHITE, tie: NAVY, bottom: "pants", bottomColor: BLACK_PANTS, item: "notes" },
  "m-02": { hair: "messy", glasses: true, top: "shirt", topColor: WHITE, tie: NAVY, bottom: "pants", bottomColor: BLACK_PANTS, item: "laptop" },
  "m-03": { hair: "messy", top: "hoodie", topColor: NAVY, lanyard: true, bottom: "pants", bottomColor: BLACK_PANTS, carry: "backpack", carryColor: 0x6b6560 },
  "m-04": { hair: "messy", top: "jacket", topColor: 0x3f6e4f, inner: WHITE, bottom: "pants", bottomColor: BLACK_PANTS, item: "laptop" },
  "m-05": { hair: "messy", top: "shirt", topColor: WHITE, tie: NAVY, bottom: "pants", bottomColor: BLACK_PANTS, carry: "briefcase", carryColor: 0x5a3d2e },
  "m-06": { hair: "messy", glasses: true, top: "cardigan", topColor: 0xcbb89a, inner: WHITE, tie: NAVY, bottom: "pants", bottomColor: BLACK_PANTS, item: "notes" },
  "m-07": { hair: "messy", top: "jacket", topColor: 0x2b3a5c, inner: WHITE, bottom: "pants", bottomColor: BLACK_PANTS, item: "laptop" },
  "m-08": { hair: "messy", glasses: true, top: "shirt", topColor: 0x2f4a7a, lanyard: true, bottom: "pants", bottomColor: BLACK_PANTS, item: "laptop" },
  "m-09": { hair: "messy", headphones: 0xe9ebef, top: "hoodie", topColor: NAVY, bottom: "pants", bottomColor: NAVY_PANTS, carry: "backpack", carryColor: NAVY, item: "laptop" },
  "m-10": { hair: "messy", top: "shirt", topColor: WHITE, tie: NAVY, bottom: "pants", bottomColor: BLACK_PANTS, item: "coffee" },
  "m-11": { hair: "messy", top: "jacket", topColor: 0xd7a53a, inner: 0xe9e4dc, bottom: "pants", bottomColor: NAVY_PANTS, carry: "backpack", carryColor: 0x2b2d33, item: "phone" },
  "m-12": { hair: "messy", top: "vest", topColor: 0x2b3550, inner: 0xc5d8ee, tie: NAVY, bottom: "pants", bottomColor: BLACK_PANTS, item: "tablet" },
  "m-13": { hair: "messy", top: "shirt", topColor: WHITE, lanyard: true, bottom: "pants", bottomColor: BLACK_PANTS, item: "laptop" },
  "m-14": { hair: "messy", glasses: true, top: "hoodie", topColor: 0x3f6e4f, bottom: "pants", bottomColor: BLACK_PANTS, item: "laptop" },
  "m-15": { hair: "messy", top: "shirt", topColor: 0x232c45, bottom: "pants", bottomColor: BLACK_PANTS, item: "laptop" },
  "m-16": { hair: "messy", top: "shirt", topColor: 0x6d8fc4, bottom: "pants", bottomColor: BLACK_PANTS, item: "coffee" },
  "m-17": { hair: "messy", top: "blazer", topColor: 0x232a3d, inner: WHITE, tie: 0xc0392b, bottom: "pants", bottomColor: BLACK_PANTS, carry: "briefcase", carryColor: 0x5a3d2e },
  "m-18": { hair: "messy", top: "hoodie", topColor: 0x2f5d45, bottom: "pants", bottomColor: BLACK_PANTS, carry: "backpack", carryColor: 0x2b2d33 },
  "m-19": { hair: "messy", top: "shirt", topColor: 0xb3c9e8, tie: NAVY, bottom: "pants", bottomColor: BLACK_PANTS, item: "laptop" },
  "m-20": { hair: "messy", headphones: 0x2a2d33, top: "hoodie", topColor: 0x1f2125, bottom: "pants", bottomColor: BLACK_PANTS, carry: "backpack", carryColor: 0x2b2d33, item: "phone" },
};

const FALLBACK: CharacterLook = { hair: "messy", top: "shirt", topColor: WHITE, bottom: "pants", bottomColor: BLACK_PANTS };

export function lookForCharacter(id: string | null | undefined): CharacterLook {
  return (id && CHARACTER_LOOKS[id]) || FALLBACK;
}
