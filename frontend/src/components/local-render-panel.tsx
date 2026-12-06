"use client";

// Story-video pictures and clips drawn on the owner's laptop (local ComfyUI, free). The server
// queues the jobs, the render agent on the laptop picks them up, and the video is assembled once
// every job has finished; scenes the laptop could not draw fall back to the paid image provider.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Laptop, Square } from "lucide-react";
import { useState } from "react";

import { useToast } from "@/components/providers";
import { Button, Select } from "@/components/ui";
import { get, post } from "@/lib/api";
import { apiErrorMessage, timeAgo } from "@/lib/utils";

type Count = { total: number; done: number; failed: number };
type LocalRender = {
  enabled: boolean;
  agent_online: boolean;
  agent_last_seen: string | null;
  project_status: string;
  images: Count;
  clips: Count;
  current: { kind: "image" | "clip"; scene_key: string } | null;
  active: boolean;
};

/** Minutes the laptop still needs: about 1 per picture and 11 per clip. */
function minutesLeft(state: LocalRender) {
  const pictures = state.images.total - state.images.done - state.images.failed;
  const clips = state.clips.total - state.clips.done - state.clips.failed;
  return Math.max(0, pictures) + Math.max(0, clips) * 11;
}

export function LocalRenderPanel({ projectId }: { projectId: string }) {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [aspect, setAspect] = useState("16:9");
  const state = useQuery({
    queryKey: ["local-render", projectId],
    queryFn: () => get<LocalRender>(`/content/projects/${projectId}/local-render`),
    refetchInterval: (query) => (query.state.data?.active || query.state.data?.project_status === "assembling" ? 10000 : 30000),
  });
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["local-render", projectId] });
    await queryClient.invalidateQueries({ queryKey: ["content-assets", projectId] });
  };
  const start = useMutation({
    mutationFn: () => post<LocalRender>(`/content/projects/${projectId}/local-render`, { aspect_ratio: aspect }),
    onSuccess: async () => {
      toast({ title: "Dikirim ke laptop", description: "Gambar dan animasi mulai dibuat di laptop.", tone: "success" });
      await refresh();
    },
    onError: (error) => toast({ title: "Belum bisa mulai", description: apiErrorMessage(error), tone: "error" }),
  });
  const cancel = useMutation({
    mutationFn: () => post<LocalRender>(`/content/projects/${projectId}/local-render/cancel`, {}),
    onSuccess: refresh,
    onError: (error) => toast({ title: "Gagal membatalkan", description: apiErrorMessage(error), tone: "error" }),
  });

  const data = state.data;
  if (!data || !data.enabled) return null;
  const assembling = data.project_status === "assembling";
  const minutes = minutesLeft(data);

  return (
    <section>
      <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-300">
        <Laptop className="size-3.5" /> Gambar anime di laptop
        <span className="ml-auto flex items-center gap-1 text-[10px] font-normal text-slate-500">
          <span className={`inline-block size-1.5 rounded-full ${data.agent_online ? "bg-emerald-400" : "bg-slate-600"}`} />
          {data.agent_online
            ? "Laptop siap"
            : data.agent_last_seen
              ? `Laptop terakhir aktif ${timeAgo(data.agent_last_seen)}`
              : "Laptop belum pernah tersambung"}
        </span>
      </p>
      <div className="space-y-2 rounded-lg border border-white/8 p-2.5 text-[11px] text-slate-300">
        {data.active || assembling ? (
          <>
            <p>
              Gambar {data.images.done}/{data.images.total} · Animasi {data.clips.done}/{data.clips.total}
              {data.images.failed + data.clips.failed > 0 ? ` · ${data.images.failed + data.clips.failed} gagal` : ""}
            </p>
            <p className="text-[10px] text-slate-500">
              {assembling
                ? "Semua selesai di laptop. Server sedang merakit videonya…"
                : `${data.current ? (data.current.kind === "image" ? "Sedang menggambar adegan" : "Sedang menganimasikan adegan") : "Menunggu laptop"} · sisa sekitar ${minutes} menit${data.agent_online ? "" : " (laptop sedang mati: dilanjutkan saat menyala lagi)"}`}
            </p>
            {data.active ? (
              <Button size="sm" variant="outline" loading={cancel.isPending} onClick={() => cancel.mutate()}>
                <Square className="size-3" /> Batalkan
              </Button>
            ) : null}
          </>
        ) : (
          <>
            <p className="text-[10px] leading-relaxed text-slate-500">
              Semua adegan digambar bergaya anime dan adegan paling dramatis dianimasikan di laptop. Gratis, tapi laptop
              harus menyala dengan Render Agent terbuka: sekitar 1 menit per gambar dan 11 menit per animasi. Butuh naskah
              dan voice-over. Videonya dirakit otomatis setelah selesai.
            </p>
            <div className="flex items-center gap-1.5">
              <Select value={aspect} onChange={(event) => setAspect(event.target.value)} className="h-8 w-24 text-xs">
                <option value="16:9">16:9</option>
                <option value="9:16">9:16</option>
                <option value="1:1">1:1</option>
              </Select>
              <Button size="sm" disabled={!data.agent_online} loading={start.isPending} onClick={() => start.mutate()}>
                <Laptop className="size-3.5" /> Buat di laptop
              </Button>
            </div>
            {start.isError ? (
              <p className="text-[10px] leading-relaxed text-amber-300">{apiErrorMessage(start.error)}</p>
            ) : null}
            {data.project_status === "render_failed" ? (
              <p className="text-[10px] text-rose-300">Perakitan video terakhir gagal. Coba lagi.</p>
            ) : null}
          </>
        )}
      </div>
    </section>
  );
}
