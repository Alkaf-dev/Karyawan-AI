"use client";

// Character Library panel (drag a character into a room, or pick one and click a floor tile) and
// the inspector for a placed character. Visual only: placing, moving or linking a character never
// creates, activates or changes an AI agent; a link only shows that agent's name and state.
import { useMemo, useState } from "react";
import { Armchair, Hand, Link2, MousePointerClick, Move, PersonStanding, Repeat, Trash2, Unlink } from "lucide-react";

import { OfficeCharacter } from "@/components/office/office-character";
import { Button, Field, Input, Select } from "@/components/ui";
import {
  ACTIVITY_LABELS,
  CHARACTER_DRAG_TYPE,
  CHARACTERS,
  CHARACTER_CATEGORIES,
  CHARACTER_GENDERS,
  GENDER_LABELS,
  ROLE_LABELS,
  filterCharacters,
  getCharacter,
  inCategory,
  type CharacterActivity,
  type CharacterGender,
  type CharacterRole,
} from "@/lib/office-characters";
import type { OfficeEmployee, OfficePlacement, OfficeRoom } from "@/lib/office-types";
import { cn } from "@/lib/utils";

const chip = (active: boolean) =>
  cn(
    "rounded-full border px-2 py-0.5 text-[10px] font-medium transition disabled:cursor-not-allowed disabled:opacity-40",
    active ? "border-teal-400/50 bg-teal-400/15 text-teal-100" : "border-white/10 text-slate-400 hover:border-white/25 hover:text-white",
  );

/** The library as a palette: drag a tile onto the 3D office, or click it then click a room. */
export function CharacterLibraryPanel({
  armed,
  onArm,
  placedCount,
  limit,
}: {
  /** Character waiting for a floor click, if any. */
  armed: string | null;
  onArm: (characterId: string | null) => void;
  placedCount: number;
  limit: number;
}) {
  const [gender, setGender] = useState<CharacterGender | null>(null);
  const [category, setCategory] = useState<string | null>(null);
  const list = useMemo(() => filterCharacters({ gender, category }), [gender, category]);
  const full = placedCount >= limit;

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1">
        <button type="button" className={chip(gender === null && category === null)} onClick={() => { setGender(null); setCategory(null); }}>
          All
        </button>
        {CHARACTER_GENDERS.map((item) => (
          <button key={item} type="button" className={chip(gender === item)} onClick={() => setGender(gender === item ? null : item)}>
            {GENDER_LABELS[item]}
          </button>
        ))}
        {CHARACTER_CATEGORIES.map((item) => {
          const count = CHARACTERS.filter((character) => inCategory(item, character)).length;
          return (
            <button
              key={item.key}
              type="button"
              disabled={count === 0}
              title={count === 0 ? "Belum ada karakter untuk kategori ini di library" : undefined}
              className={chip(category === item.key)}
              onClick={() => setCategory(category === item.key ? null : item.key)}
            >
              {item.label}
            </button>
          );
        })}
      </div>
      <div className="grid max-h-56 grid-cols-5 gap-1.5 overflow-y-auto pr-0.5">
        {list.map((character) => {
          const active = armed === character.id;
          return (
            <button
              key={character.id}
              type="button"
              draggable={!full}
              disabled={full}
              onDragStart={(event) => {
                event.dataTransfer.setData(CHARACTER_DRAG_TYPE, character.id);
                event.dataTransfer.setData("text/plain", character.id);
                event.dataTransfer.effectAllowed = "copy";
              }}
              onClick={() => onArm(active ? null : character.id)}
              title={`${character.name} · ${character.id} — seret ke ruangan, atau klik lalu klik lantai`}
              className={cn(
                "relative flex cursor-grab flex-col items-center rounded-lg border p-1 transition active:cursor-grabbing disabled:cursor-not-allowed disabled:opacity-40",
                active ? "border-teal-400/70 bg-teal-400/15" : "border-white/10 bg-white/[0.03] hover:border-white/25",
              )}
            >
              <div className="aspect-[2/3] w-full overflow-hidden">
                <OfficeCharacter character={character} />
              </div>
              <span className="text-[9px] text-slate-500">{character.id}</span>
            </button>
          );
        })}
      </div>
      <p className="flex items-center gap-1.5 text-[10px] leading-snug text-slate-500">
        {armed ? (
          <>
            <MousePointerClick className="size-3 shrink-0 text-teal-300" />
            Klik lantai ruangan untuk menaruh {armed}. Klik kartunya lagi untuk batal.
          </>
        ) : full ? (
          <>Batas {limit} karakter tercapai. Hapus satu untuk menaruh yang baru.</>
        ) : (
          <>
            <Hand className="size-3 shrink-0 text-teal-300/70" />
            Seret ke ruangan di tampilan 3D. Hanya tampilan: tidak membuat atau mengaktifkan agen.
          </>
        )}
      </p>
    </div>
  );
}

export type PlacementChange = Partial<{
  character_id: string;
  posture: "standing" | "sitting";
  activity: string;
  role: string | null;
  label: string;
  employee_id: string | null;
}>;

/** Settings of one placed character. */
export function PlacementInspector({
  placement,
  room,
  employees,
  linkedIds,
  busy,
  moving,
  onChange,
  onSwap,
  onMove,
  onRemove,
}: {
  placement: OfficePlacement;
  room: OfficeRoom | undefined;
  employees: OfficeEmployee[];
  /** Employees already linked to another placed character. */
  linkedIds: Set<string>;
  busy: boolean;
  moving: boolean;
  onChange: (change: PlacementChange) => void;
  onSwap: () => void;
  onMove: () => void;
  onRemove: () => void;
}) {
  const character = getCharacter(placement.character_id);
  const [label, setLabel] = useState(placement.label);
  const linked = placement.employee_id ? employees.find((item) => item.id === placement.employee_id) : undefined;

  return (
    <div className="space-y-3">
      <div className="flex gap-3">
        <div className="h-24 w-16 shrink-0 overflow-hidden rounded-lg border border-white/10 bg-white/[0.04]">
          <OfficeCharacter character={character} />
        </div>
        <div className="min-w-0 flex-1 space-y-1">
          <p className="truncate text-sm font-semibold text-white">{placement.label || character?.name || placement.character_id}</p>
          <p className="text-[11px] text-slate-400">
            {placement.character_id} · {room?.name ?? "ruangan"} · {placement.posture === "sitting" ? "duduk" : "berdiri"}
          </p>
          <p className="text-[11px] text-slate-500">
            {linked ? (
              <>
                Terhubung ke <span className="text-slate-300">{linked.name}</span> ({linked.agent_status})
              </>
            ) : (
              "Belum terhubung ke agen"
            )}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-1.5">
        <Button variant="secondary" size="sm" disabled={busy} onClick={onSwap}>
          <Repeat className="size-3.5" />
          Ganti karakter
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={busy}
          onClick={() => onChange({ posture: placement.posture === "sitting" ? "standing" : "sitting" })}
        >
          {placement.posture === "sitting" ? <PersonStanding className="size-3.5" /> : <Armchair className="size-3.5" />}
          {placement.posture === "sitting" ? "Berdiri" : "Duduk"}
        </Button>
        <Button variant={moving ? "primary" : "secondary"} size="sm" disabled={busy} onClick={onMove}>
          <Move className="size-3.5" />
          {moving ? "Klik lantai…" : "Pindahkan"}
        </Button>
        <Button variant="outline" size="sm" disabled={busy} onClick={onRemove}>
          <Trash2 className="size-3.5" />
          Hapus
        </Button>
      </div>

      <Field label="Nama tampilan">
        <Input
          value={label}
          maxLength={80}
          placeholder={character?.name ?? ""}
          onChange={(event) => setLabel(event.target.value)}
          onBlur={() => label !== placement.label && onChange({ label })}
          className="h-9 text-xs"
        />
      </Field>
      <div className="grid grid-cols-2 gap-2">
        <Field label="Aktivitas">
          <Select value={placement.activity} disabled={busy} onChange={(event) => onChange({ activity: event.target.value })} className="h-9 text-xs">
            <option value="auto">Otomatis</option>
            {(Object.keys(ACTIVITY_LABELS) as CharacterActivity[])
              .filter((activity) => activity !== "walking")
              .map((activity) => (
                <option key={activity} value={activity}>
                  {ACTIVITY_LABELS[activity]}
                </option>
              ))}
          </Select>
        </Field>
        <Field label="Role">
          <Select
            value={placement.role ?? ""}
            disabled={busy}
            onChange={(event) => onChange({ role: event.target.value || null })}
            className="h-9 text-xs"
          >
            <option value="">{character ? `${ROLE_LABELS[character.role]} (bawaan)` : "Bawaan"}</option>
            {(Object.keys(ROLE_LABELS) as CharacterRole[]).map((role) => (
              <option key={role} value={role}>
                {ROLE_LABELS[role]}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label="Hubungkan ke agen" hint="Hanya tampilan: agen tidak diaktifkan atau diubah.">
        <div className="flex gap-1.5">
          <Select
            value={placement.employee_id ?? ""}
            disabled={busy}
            onChange={(event) => onChange({ employee_id: event.target.value || null })}
            className="h-9 flex-1 text-xs"
          >
            <option value="">Tidak terhubung</option>
            {employees.map((employee) => (
              <option key={employee.id} value={employee.id} disabled={linkedIds.has(employee.id) && employee.id !== placement.employee_id}>
                {employee.name} · {employee.role_title}
              </option>
            ))}
          </Select>
          {placement.employee_id ? (
            <Button variant="outline" size="sm" disabled={busy} onClick={() => onChange({ employee_id: null })} aria-label="Putuskan">
              <Unlink className="size-3.5" />
            </Button>
          ) : (
            <span className="flex w-9 items-center justify-center text-slate-600">
              <Link2 className="size-3.5" />
            </span>
          )}
        </div>
      </Field>
      {placement.activity === "auto" ? (
        <p className="text-[10px] text-slate-500">
          Otomatis: {placement.employee_id ? "mengikuti status agen yang terhubung." : "santai (atau duduk santai bila duduk)."}
        </p>
      ) : null}
    </div>
  );
}
