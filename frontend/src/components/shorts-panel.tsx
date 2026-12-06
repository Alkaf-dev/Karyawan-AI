"use client";

// YouTube Shorts cut on the server from the project's finished story video: the best moments of
// the narration in a 9:16 frame with the hook on top and big captions. Free; nothing is uploaded.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, Scissors } from "lucide-react";

import { useToast } from "@/components/providers";
import { Button } from "@/components/ui";
import { API_URL, get, post } from "@/lib/api";
import { apiErrorMessage } from "@/lib/utils";

type Short = {
  id: string;
  status: "rendering" | "ready" | "failed";
  url: string | null;
  title: string;
  hook: string;
  description: string;
  start: number | null;
  seconds: number | null;
  picked_by: "planner" | "auto" | "planner+auto" | null;
  error: string | null;
};

/** Files under /media are served by the API host (same origin in production). */
function mediaUrl(url: string) {
  return /^https?:\/\//.test(url) ? url : `${API_URL.replace(/\/api\/v1$/, "")}${url}`;
}

function clock(seconds: number | null) {
  if (seconds == null) return "";
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

export function ShortsPanel({ projectId, hasVideo }: { projectId: string; hasVideo: boolean }) {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const shorts = useQuery({
    queryKey: ["shorts", projectId],
    queryFn: () => get<Short[]>(`/content/projects/${projectId}/shorts`),
    refetchInterval: (query) => ((query.state.data ?? []).some((s) => s.status === "rendering") ? 5000 : false),
  });
  const make = useMutation({
    mutationFn: () => post<Short[]>(`/content/projects/${projectId}/shorts`, { count: 3 }),
    onSuccess: async (data) => {
      queryClient.setQueryData(["shorts", projectId], data);
      toast({ title: "Shorts sedang dibuat", description: "Biasanya selesai dalam 2–3 menit.", tone: "success" });
      await queryClient.invalidateQueries({ queryKey: ["content-assets", projectId] });
    },
  });
  const copy = async (short: Short) => {
    try {
      await navigator.clipboard.writeText(`${short.title}\n\n${short.description}`);
      toast({ title: "Disalin", description: "Judul dan deskripsi siap ditempel di YouTube.", tone: "success" });
    } catch {
      toast({ title: "Gagal menyalin", description: "Salin manual dari teks di bawah video.", tone: "error" });
    }
  };

  const list = shorts.data ?? [];
  const busy = list.some((s) => s.status === "rendering");
  const auto = list.length > 0 && list.every((s) => s.picked_by === "auto");

  return (
    <section>
      <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-300">
        <Scissors className="size-3.5" /> Shorts ({list.filter((s) => s.status === "ready").length})
      </p>
      <div className="space-y-2 rounded-lg border border-white/8 p-2.5 text-[11px] text-slate-300">
        <p className="text-[10px] leading-relaxed text-slate-500">
          3 potongan vertikal (maks. 58 detik) dari momen terbaik video panjang, lengkap dengan judul, teks berjalan, dan
          ajakan menonton video lengkapnya. Gratis. Membuat ulang akan mengganti Shorts yang lama.
        </p>
        <Button
          size="sm"
          disabled={!hasVideo || busy}
          loading={make.isPending}
          onClick={() => make.mutate()}
          title={hasVideo ? undefined : "Buat video panjangnya dulu"}
        >
          <Scissors className="size-3.5" /> {list.length ? "Buat ulang Shorts" : "Buat Shorts"}
        </Button>
        {!hasVideo ? <p className="text-[10px] text-slate-500">Buat video panjangnya dulu.</p> : null}
        {make.isError ? <p className="text-[10px] leading-relaxed text-amber-300">{apiErrorMessage(make.error)}</p> : null}
        {auto ? (
          <p className="text-[10px] text-slate-500">
            Gemini sedang penuh, jadi momen dipilih otomatis dari adegan beranimasi dan judulnya memakai judul bagian.
          </p>
        ) : null}
        <div className="space-y-2">
          {list.map((short) => (
            <div key={short.id} className="flex gap-2.5 rounded-lg border border-white/8 p-2">
              {short.status === "ready" && short.url ? (
                <video
                  src={mediaUrl(short.url)}
                  controls
                  preload="metadata"
                  className="aspect-[9/16] w-24 shrink-0 rounded-md bg-black object-cover"
                />
              ) : (
                <div className="flex aspect-[9/16] w-24 shrink-0 items-center justify-center rounded-md bg-white/5 px-1 text-center text-[10px] text-slate-500">
                  {short.status === "failed" ? "Gagal" : "Sedang dibuat…"}
                </div>
              )}
              <div className="min-w-0 flex-1 space-y-1">
                <p className="text-[11px] font-medium text-slate-200">{short.title}</p>
                <p className="text-[10px] text-slate-500">
                  Dari menit {clock(short.start)} · {Math.round(short.seconds ?? 0)} detik
                </p>
                {short.status === "failed" && short.error ? (
                  <p className="text-[10px] text-rose-300">{short.error}</p>
                ) : null}
                <p className="line-clamp-3 whitespace-pre-line text-[10px] text-slate-400">{short.description}</p>
                {short.status === "ready" && short.url ? (
                  <div className="flex gap-1.5 pt-0.5">
                    <a
                      href={mediaUrl(short.url)}
                      download
                      className="inline-flex h-7 items-center gap-1 rounded-md border border-white/10 px-2 text-[10px] text-slate-200 hover:bg-white/5"
                    >
                      <Download className="size-3" /> Unduh
                    </a>
                    <button
                      type="button"
                      onClick={() => copy(short)}
                      className="inline-flex h-7 items-center gap-1 rounded-md border border-white/10 px-2 text-[10px] text-slate-200 hover:bg-white/5"
                    >
                      <Copy className="size-3" /> Salin judul & deskripsi
                    </button>
                  </div>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
