"use client";

// Character Asset Library UI: the still PNG of a library character, and a picker filtered by
// gender and role. Visual only: choosing a character never changes what an AI agent can do.
import { useMemo, useState } from "react";
import { Check, Sparkles } from "lucide-react";

import {
  CHARACTERS,
  CHARACTER_CATEGORIES,
  inCategory,
  CHARACTER_GENDERS,
  GENDER_LABELS,
  ROLE_LABELS,
  characterReferenceSrc,
  filterCharacters,
  type CharacterGender,
  type OfficeCharacterEntry,
} from "@/lib/office-characters";
import { cn } from "@/lib/utils";

/** A library character's reference PNG (transparent), never cropped (object-fit: contain). */
export function OfficeCharacter({
  character,
  className,
  priority = false,
}: {
  character: OfficeCharacterEntry | null | undefined;
  className?: string;
  priority?: boolean;
}) {
  if (!character) return null;
  return (
    // eslint-disable-next-line @next/next/no-img-element -- static transparent PNGs served as-is from public/
    <img
      className={cn("h-full w-full select-none object-contain", className)}
      src={characterReferenceSrc(character)}
      alt={`${character.name} (${character.id})`}
      loading={priority ? "eager" : "lazy"}
      draggable={false}
    />
  );
}

type PickerProps = {
  /** Currently worn character. */
  value: OfficeCharacterEntry | null;
  /** The automatic pick for this employee, offered as "Otomatis"; leave out to offer none. */
  automatic?: OfficeCharacterEntry;
  /** True when `value` is an explicit choice rather than the automatic one. */
  chosen: boolean;
  busy?: boolean;
  onPick: (character: OfficeCharacterEntry | null) => void;
};

/** Grid of all library characters with gender and category filters; `null` means "back to automatic". */
export function CharacterPicker({ value, automatic, chosen, busy = false, onPick }: PickerProps) {
  const [gender, setGender] = useState<CharacterGender | null>(null);
  const [category, setCategory] = useState<string | null>(null);
  const list = useMemo(() => filterCharacters({ gender, category }), [gender, category]);

  const chip = (active: boolean) =>
    cn(
      "rounded-full border px-2.5 py-1 text-[11px] font-medium transition",
      active ? "border-teal-400/50 bg-teal-400/15 text-teal-100" : "border-white/10 text-slate-400 hover:border-white/25 hover:text-white",
    );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1.5">
        <button type="button" className={chip(gender === null)} onClick={() => setGender(null)}>
          All Characters
        </button>
        {CHARACTER_GENDERS.map((item) => (
          <button key={item} type="button" className={chip(gender === item)} onClick={() => setGender(item)}>
            {GENDER_LABELS[item]}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap gap-1.5">
        <button type="button" className={chip(category === null)} onClick={() => setCategory(null)}>
          Semua role
        </button>
        {CHARACTER_CATEGORIES.map((item) => {
          const count = CHARACTERS.filter((character) => inCategory(item, character)).length;
          return (
            <button
              key={item.key}
              type="button"
              disabled={count === 0}
              title={count === 0 ? "Belum ada karakter untuk kategori ini di library" : undefined}
              className={cn(chip(category === item.key), "disabled:cursor-not-allowed disabled:opacity-40")}
              onClick={() => setCategory(item.key)}
            >
              {item.label} <span className="opacity-60">{count}</span>
            </button>
          );
        })}
      </div>

      <div className="grid max-h-[52vh] grid-cols-3 gap-2 overflow-y-auto pr-1 sm:grid-cols-4 md:grid-cols-5">
        {automatic ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => onPick(null)}
            className={cn(
              "relative flex flex-col items-center rounded-xl border p-2 text-center transition disabled:opacity-50",
              !chosen ? "border-teal-400/60 bg-teal-400/10" : "border-white/10 bg-white/[0.03] hover:border-white/25",
            )}
          >
            <div className="relative aspect-[2/3] w-full overflow-hidden">
              <OfficeCharacter character={automatic} className="opacity-70" />
              <Sparkles className="absolute right-1 top-1 size-3.5 text-teal-300" />
            </div>
            <span className="mt-1 text-[10px] font-semibold text-slate-200">Otomatis</span>
            <span className="text-[9px] text-slate-500">sesuai role</span>
          </button>
        ) : null}
        {list.map((character) => {
          const active = chosen && value?.id === character.id;
          return (
            <button
              key={character.id}
              type="button"
              disabled={busy}
              onClick={() => onPick(character)}
              title={`${character.name} · ${character.id}`}
              className={cn(
                "relative flex flex-col items-center rounded-xl border p-2 text-center transition disabled:opacity-50",
                active ? "border-teal-400/60 bg-teal-400/10" : "border-white/10 bg-white/[0.03] hover:border-white/25",
              )}
            >
              <div className="aspect-[2/3] w-full overflow-hidden">
                <OfficeCharacter character={character} />
              </div>
              {active ? <Check className="absolute right-1.5 top-1.5 size-3.5 text-teal-300" /> : null}
              <span className="mt-1 text-[10px] font-semibold text-slate-200">{ROLE_LABELS[character.role]}</span>
              <span className="text-[9px] text-slate-500">
                {character.id} · {GENDER_LABELS[character.gender]}
              </span>
            </button>
          );
        })}
      </div>
      {list.length === 0 ? <p className="text-xs text-slate-500">Tidak ada karakter dengan filter ini.</p> : null}
    </div>
  );
}
