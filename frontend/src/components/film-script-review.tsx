"use client";

// The owner reads the script, checks it with an ustadz outside the app, then approves it or sends
// per-shot notes so only the marked shots are rewritten.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, RefreshCw } from "lucide-react";
import { useState } from "react";

import { FilmRefs } from "@/components/film-refs";
import { useToast } from "@/components/providers";
import { Badge, Button, Card, CardHeader, Textarea } from "@/components/ui";
import { post } from "@/lib/api";
import { MISSING_REF, type FilmEpisode, type FilmShot } from "@/lib/film-types";
import { apiErrorMessage } from "@/lib/utils";

function clock(seconds: number) {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function needsReference(shot: FilmShot) {
  // Same fields and case-insensitive match as the backend's has_missing_reference.
  const marker = MISSING_REF.toLowerCase();
  return [shot.narration, shot.dialogue?.line ?? "", shot.source_ref].some((text) =>
    (text ?? "").toLowerCase().includes(marker),
  );
}

export function FilmScriptReview({ episode }: { episode: FilmEpisode }) {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [notes, setNotes] = useState<Record<number, string>>({});
  const flagged = episode.shots.filter(needsReference).map((shot) => shot.number);
  const pendingRewrite = episode.shots.filter((shot) => shot.approval === "rewrite_requested").map((shot) => shot.number);
  const noteCount = Object.values(notes).filter((note) => note.trim()).length;

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["film-episode", episode.id] });
  const approve = useMutation({
    mutationFn: () => post(`/films/episodes/${episode.id}/approve`),
    onSuccess: async () => {
      toast({ title: "Naskah disetujui", description: "Prompt Flow siap di Paket Flow.", tone: "success" });
      await refresh();
    },
    onError: (error) => toast({ title: "Belum bisa disetujui", description: apiErrorMessage(error), tone: "error" }),
  });
  const reject = useMutation({
    mutationFn: () => {
      const payload: Record<string, string> = {};
      for (const [number, note] of Object.entries(notes)) if (note.trim()) payload[number] = note.trim();
      return post(`/films/episodes/${episode.id}/reject`, { notes: payload });
    },
    onSuccess: async () => {
      setNotes({});
      toast({ title: "Catatan terkirim", description: "Adegan yang ditandai ditulis ulang.", tone: "success" });
      await refresh();
    },
    onError: async (error) => {
      toast({ title: "Gagal menulis ulang", description: apiErrorMessage(error), tone: "error" });
      await refresh();
    },
  });

  const blockReason = flagged.length
    ? `Masih ada ${MISSING_REF} di adegan ${flagged.join(", ")}. Beri catatan dan tulis ulang dulu.`
    : pendingRewrite.length
      ? `Adegan ${pendingRewrite.join(", ")} masih menunggu ditulis ulang.`
      : "";

  return (
    <Card>
      <CardHeader
        title={`Episode ${episode.number}: ${episode.title}`}
        description={episode.lesson ? `Pelajaran: ${episode.lesson}` : undefined}
        action={<Badge tone="warning">Perlu disetujui</Badge>}
      />
      <div className="space-y-4 p-5">
        <p className="text-xs text-amber-200">Cek dulu ke ustadz sebelum menyetujui.</p>
        <FilmRefs refs={episode.refs ?? null} />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-left text-xs">
            <thead>
              <tr className="border-b border-white/8 text-[10px] uppercase tracking-[0.12em] text-slate-500">
                <th scope="col" className="py-2 pr-2 font-medium">No</th>
                <th scope="col" className="py-2 pr-2 font-medium">Waktu</th>
                <th scope="col" className="py-2 pr-2 font-medium">Lokasi</th>
                <th scope="col" className="py-2 pr-2 font-medium">Aksi</th>
                <th scope="col" className="py-2 pr-2 font-medium">Dialog</th>
                <th scope="col" className="py-2 pr-2 font-medium">Narasi</th>
                <th scope="col" className="py-2 pr-2 font-medium">Rujukan</th>
                <th scope="col" className="py-2 font-medium">Catatan</th>
              </tr>
            </thead>
            <tbody>
              {episode.shots.map((shot) => (
                <tr key={shot.id} className="border-b border-white/5 align-top text-slate-300">
                  <td className="py-2 pr-2 font-mono text-teal-200">{shot.number}</td>
                  <td className="py-2 pr-2 font-mono">{clock(shot.start_seconds)}</td>
                  <td className="py-2 pr-2">{shot.location}</td>
                  <td className="py-2 pr-2">
                    <ul className="space-y-0.5">
                      {shot.actions.map((action) => (
                        <li key={`${action.from}-${action.to}`}>
                          <span className="font-mono text-slate-500">
                            {action.from}-{action.to}s
                          </span>{" "}
                          {action.text}
                        </li>
                      ))}
                    </ul>
                  </td>
                  <td className="py-2 pr-2">
                    {shot.dialogue ? `${shot.dialogue.speaker}: “${shot.dialogue.line}”` : "-"}
                  </td>
                  <td className="py-2 pr-2">{shot.narration || "-"}</td>
                  <td className={`py-2 pr-2 ${needsReference(shot) ? "text-rose-300" : "text-slate-400"}`}>
                    {shot.source_ref || "-"}
                  </td>
                  <td className="min-w-[180px] py-2">
                    {shot.approval === "rewrite_requested" ? (
                      <p className="mb-1 text-[10px] text-amber-300">Menunggu ditulis ulang</p>
                    ) : null}
                    <Textarea
                      rows={2}
                      value={notes[shot.number] ?? ""}
                      onChange={(event) => setNotes((current) => ({ ...current, [shot.number]: event.target.value }))}
                      placeholder="Catatan untuk adegan ini"
                      aria-label={`Catatan adegan ${shot.number}`}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {blockReason ? <p className="text-xs text-rose-300">{blockReason}</p> : null}
        <div className="flex flex-wrap gap-2">
          <Button loading={approve.isPending} disabled={Boolean(blockReason)} onClick={() => approve.mutate()}>
            <Check className="size-4" /> Setujui naskah
          </Button>
          <Button
            variant="outline"
            loading={reject.isPending}
            disabled={noteCount === 0}
            onClick={() => reject.mutate()}
          >
            <RefreshCw className="size-4" /> Kirim catatan &amp; tulis ulang
          </Button>
        </div>
        {noteCount === 0 ? (
          <p className="text-[10px] text-slate-500">Isi catatan di minimal satu adegan untuk menulis ulang.</p>
        ) : null}
      </div>
    </Card>
  );
}
