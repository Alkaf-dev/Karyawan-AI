"use client";

// The daily Google Flow pack: per approved shot the owner copies the prompt, makes the clip in Flow
// (from the prompt alone, or with the Umar/Kakek sheets made in Flow; with laptop pictures on, from the
// downloaded start picture), then uploads the MP4 here.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Brush, Check, Copy, Download, Pencil, RefreshCw, Upload, UserRound } from "lucide-react";
import { useRef, useState } from "react";

import { useToast } from "@/components/providers";
import { Badge, Button, Card, CardHeader, Input, Progress, Textarea } from "@/components/ui";
import { get, patch, post, postBinary } from "@/lib/api";
import { mediaUrl } from "@/lib/media";
import type { FilmEpisode, FilmPack, FilmPackShot, FilmShot } from "@/lib/film-types";
import { apiErrorMessage } from "@/lib/utils";

const MAX_CLIP_BYTES = 80 * 1024 * 1024;
const MAX_SHEET_BYTES = 15 * 1024 * 1024;

const MODE_HINTS: Record<string, string> = {
  "Text to Video": "Tempel prompt saja.",
  "Ingredients to Video": "Tambahkan gambar tokoh (lihat kartu Tokoh di atas) sebagai bahan, lalu tempel prompt.",
  "Frames to Video": "Pakai gambar awal sebagai frame pertama, lalu tempel prompt.",
};

function ShotEditor({ shot, onDone }: { shot: FilmShot; onDone: () => void }) {
  const { toast } = useToast();
  const [camera, setCamera] = useState(shot.camera);
  const [line, setLine] = useState(shot.dialogue?.line ?? "");
  const [narration, setNarration] = useState(shot.narration);
  const save = useMutation({
    mutationFn: () => {
      const changes: Record<string, unknown> = {};
      if (camera.trim() !== shot.camera) changes.camera = camera.trim();
      if (narration.trim() !== shot.narration) changes.narration = narration.trim();
      if (shot.dialogue && line.trim() !== shot.dialogue.line) {
        changes.dialogue = line.trim() ? { ...shot.dialogue, line: line.trim() } : null;
      }
      return patch(`/films/shots/${shot.id}`, changes);
    },
    onSuccess: async () => {
      toast({ title: "Adegan disimpan", tone: "success" });
      onDone();
    },
    onError: (error) => toast({ title: "Gagal menyimpan", description: apiErrorMessage(error), tone: "error" }),
  });

  return (
    <div className="space-y-2 rounded-lg border border-white/8 p-2.5">
      <label className="block text-[10px] text-slate-400">
        Kamera
        <Input value={camera} onChange={(event) => setCamera(event.target.value)} />
      </label>
      {shot.dialogue ? (
        <label className="block text-[10px] text-slate-400">
          Dialog ({shot.dialogue.speaker})
          <Input value={line} onChange={(event) => setLine(event.target.value)} />
        </label>
      ) : null}
      <label className="block text-[10px] text-slate-400">
        Narasi
        <Textarea rows={2} value={narration} onChange={(event) => setNarration(event.target.value)} />
      </label>
      <p className="text-[10px] text-amber-300">Mengubah dialog/narasi perlu disetujui lagi</p>
      <div className="flex gap-2">
        <Button size="sm" loading={save.isPending} onClick={() => save.mutate()}>
          Simpan
        </Button>
        <Button size="sm" variant="ghost" onClick={onDone}>
          Batal
        </Button>
      </div>
    </div>
  );
}

function ShotCard({
  pack,
  shot,
  today,
  pictures,
  refresh,
}: {
  pack: FilmPackShot;
  shot: FilmShot | undefined;
  today: boolean;
  pictures: boolean;
  refresh: () => Promise<void>;
}) {
  const { toast } = useToast();
  const fileInput = useRef<HTMLInputElement>(null);
  const [editing, setEditing] = useState(false);
  const approved = pack.approval === "approved";

  const upload = useMutation({
    mutationFn: async (file: File) => {
      if (file.size > MAX_CLIP_BYTES) throw new Error("Berkas terlalu besar (maksimal 80 MB).");
      return postBinary(`/films/shots/${pack.id}/clip`, file, file.type || "video/mp4");
    },
    onSuccess: async () => {
      toast({ title: `Klip adegan ${pack.number} terunggah`, tone: "success" });
      await refresh();
    },
    onError: (error) => toast({ title: "Unggah klip gagal", description: apiErrorMessage(error), tone: "error" }),
  });
  const redraw = useMutation({
    mutationFn: () => post(`/films/shots/${pack.id}/redraw`),
    onSuccess: async () => {
      toast({ title: "Gambar diantre ulang", description: "Laptop akan menggambar ulang.", tone: "success" });
      await refresh();
    },
    onError: (error) => toast({ title: "Gagal menggambar ulang", description: apiErrorMessage(error), tone: "error" }),
  });
  const approve = useMutation({
    mutationFn: () => post(`/films/shots/${pack.id}/approve`),
    onSuccess: async () => {
      toast({ title: "Adegan disetujui", tone: "success" });
      await refresh();
    },
    onError: (error) => toast({ title: "Belum bisa disetujui", description: apiErrorMessage(error), tone: "error" }),
  });
  const copy = async () => {
    if (!pack.flow_prompt) return;
    try {
      await navigator.clipboard.writeText(pack.flow_prompt);
      toast({ title: "Prompt disalin", tone: "success" });
    } catch {
      toast({ title: "Tidak bisa menyalin", description: "Salin manual dari kotak prompt.", tone: "error" });
    }
  };

  return (
    <div className="space-y-2.5 rounded-xl border border-white/8 p-3 text-xs text-slate-300">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm text-teal-200">Adegan {pack.number}</span>
        <span className="font-mono text-[10px] text-slate-500">
          {pack.start}-{pack.end}
        </span>
        {today ? <Badge tone="accent">Hari ini</Badge> : null}
        {pack.clip_url ? <Badge tone="success">Klip ada</Badge> : <Badge>Belum ada klip</Badge>}
        {!approved ? <Badge tone="warning">Perlu disetujui</Badge> : null}
        {pack.continues_from ? <Badge>Lanjutan adegan {pack.continues_from}</Badge> : <Badge>Adegan baru</Badge>}
      </div>

      {!approved ? (
        <div className="space-y-2">
          <p className="text-[11px] text-amber-200">
            Dialog/narasi diubah. Prompt disembunyikan sampai adegan ini disetujui lagi.
          </p>
          <Button size="sm" loading={approve.isPending} onClick={() => approve.mutate()}>
            <Check className="size-3.5" /> Setujui adegan
          </Button>
        </div>
      ) : (
        <div className={pictures ? "grid gap-3 md:grid-cols-[220px_1fr]" : "space-y-2"}>
          {pictures ? (
            <div className="space-y-1.5">
              {pack.frame_url ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={mediaUrl(pack.frame_url)} alt={`Gambar awal adegan ${pack.number}`} className="w-full rounded-lg border border-white/8" />
              ) : (
                <div className="flex aspect-video items-center justify-center rounded-lg border border-dashed border-white/12 p-2 text-center text-[10px] text-slate-500">
                  {pack.frame_failed ? "Gambar gagal — tekan Gambar ulang" : "Gambar belum jadi — laptop sedang menggambar"}
                </div>
              )}
              {pack.frame_url ? (
                <a
                  href={mediaUrl(pack.frame_url)}
                  download={`adegan-${pack.number}.png`}
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-center gap-1 text-teal-300 underline"
                >
                  <Download className="size-3" /> Unduh gambar
                </a>
              ) : null}
              {pack.sheet_urls.map((url, index) => (
                <a
                  key={url}
                  href={mediaUrl(url)}
                  download
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-center gap-1 text-teal-300 underline"
                >
                  <Download className="size-3" /> Lembar tokoh {index + 1}
                </a>
              ))}
            </div>
          ) : null}
          <div className="space-y-2">
            <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg border border-white/8 bg-black/30 p-2.5 font-mono text-[11px] leading-relaxed text-slate-200">
              {pack.flow_prompt}
            </pre>
            <p className="text-[10px] text-slate-500">
              Mode Flow: <span className="text-slate-300">{pack.mode}</span>
              {MODE_HINTS[pack.mode] ? ` · ${MODE_HINTS[pack.mode]}` : null}
            </p>
            <p className="text-[10px] text-teal-200">
              {pack.continues_from
                ? `Bersambung: di Flow, minta agen melanjutkan video adegan ${pack.continues_from} (jangan buat dari awal), lalu tempel prompt ini.`
                : "Tempat baru: buat video baru dari prompt ini."}
            </p>
            {pack.continues_from && pack.previous_last_frame_url ? (
              <div className="flex items-center gap-3 rounded-lg border border-teal-400/20 p-2">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={mediaUrl(pack.previous_last_frame_url)}
                  alt={`Frame terakhir adegan ${pack.continues_from}`}
                  className="w-28 rounded border border-white/8"
                />
                <div className="space-y-1 text-[10px] text-slate-400">
                  <a
                    href={mediaUrl(pack.previous_last_frame_url)}
                    download={`akhir-adegan-${pack.continues_from}.png`}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-1 text-[11px] text-teal-300 underline"
                  >
                    <Download className="size-3" /> Unduh frame terakhir adegan {pack.continues_from}
                  </a>
                  <p>Akun Flow lain: unggah gambar ini ke Flow sebagai awal video, lalu tempel prompt.</p>
                </div>
              </div>
            ) : pack.continues_from ? (
              <p className="text-[10px] text-slate-500">
                Frame terakhir muncul di sini setelah klip adegan {pack.continues_from} diunggah.
              </p>
            ) : null}
            {!pictures && pack.mode === "Ingredients to Video" ? (
              pack.sheet_urls.length ? (
                <div className="flex flex-wrap gap-3">
                  {pack.sheet_urls.map((url, index) => (
                    <a
                      key={url}
                      href={mediaUrl(url)}
                      download
                      target="_blank"
                      rel="noreferrer"
                      className="flex items-center gap-1 text-[11px] text-teal-300 underline"
                    >
                      <Download className="size-3" /> Gambar tokoh {index + 1}
                    </a>
                  ))}
                </div>
              ) : (
                <p className="text-[10px] text-amber-300">Gambar tokoh belum ada: buat dulu di kartu Tokoh di atas.</p>
              )
            ) : null}
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={copy}>
                <Copy className="size-3.5" /> Salin prompt
              </Button>
              <Button size="sm" loading={upload.isPending} onClick={() => fileInput.current?.click()}>
                <Upload className="size-3.5" /> Unggah klip
              </Button>
              <input
                ref={fileInput}
                type="file"
                accept="video/mp4"
                className="hidden"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  if (file) upload.mutate(file);
                }}
              />
              {pictures ? (
                <Button size="sm" variant="ghost" loading={redraw.isPending} onClick={() => redraw.mutate()}>
                  <Brush className="size-3.5" /> Gambar ulang
                </Button>
              ) : null}
              <Button size="sm" variant="ghost" onClick={() => setEditing((value) => !value)}>
                <Pencil className="size-3.5" /> Sunting
              </Button>
            </div>
            {upload.isError ? <p className="text-[11px] text-rose-300">{apiErrorMessage(upload.error)}</p> : null}
            {pack.clip_url ? (
              <video src={mediaUrl(pack.clip_url)} controls className="w-full max-w-sm rounded-lg border border-white/8" />
            ) : null}
            {editing && shot ? (
              <ShotEditor
                key={shot.id}
                shot={shot}
                onDone={() => {
                  setEditing(false);
                  void refresh();
                }}
              />
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}

type PackCharacter = FilmPack["characters"][number];

function CharacterCard({ character, refresh }: { character: PackCharacter; refresh: () => Promise<void> }) {
  const { toast } = useToast();
  const fileInput = useRef<HTMLInputElement>(null);
  const upload = useMutation({
    mutationFn: async (file: File) => {
      if (file.size > MAX_SHEET_BYTES) throw new Error("Gambar terlalu besar (maksimal 15 MB).");
      return postBinary(`/films/characters/${character.id}/sheet`, file, file.type || "image/png");
    },
    onSuccess: async () => {
      toast({ title: `Gambar ${character.name} tersimpan`, tone: "success" });
      await refresh();
    },
    onError: (error) => toast({ title: "Unggah gambar gagal", description: apiErrorMessage(error), tone: "error" }),
  });
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(character.sheet_prompt);
      toast({ title: "Prompt gambar disalin", tone: "success" });
    } catch {
      toast({ title: "Tidak bisa menyalin", description: "Salin manual dari kotak prompt.", tone: "error" });
    }
  };

  return (
    <div className="space-y-2 rounded-xl border border-white/8 p-3 text-xs text-slate-300">
      <div className="flex items-center gap-2">
        <UserRound className="size-3.5 text-teal-300" />
        <span className="font-mono text-sm text-teal-200">{character.name}</span>
        {character.sheet_url ? <Badge tone="success">Gambar ada</Badge> : <Badge tone="warning">Belum ada gambar</Badge>}
      </div>
      {character.sheet_url ? (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={mediaUrl(character.sheet_url)} alt={`Gambar tokoh ${character.name}`} className="w-full max-w-xs rounded-lg border border-white/8" />
          <a
            href={mediaUrl(character.sheet_url)}
            download
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-1 text-teal-300 underline"
          >
            <Download className="size-3" /> Unduh gambar {character.name}
          </a>
        </>
      ) : (
        <p className="text-[11px] text-slate-400">
          Buat sekali di Flow (pembuatan gambar) dengan prompt ini, lalu unggah hasilnya di sini.
        </p>
      )}
      <pre className="max-h-32 overflow-auto whitespace-pre-wrap rounded-lg border border-white/8 bg-black/30 p-2.5 font-mono text-[11px] leading-relaxed text-slate-200">
        {character.sheet_prompt}
      </pre>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={copy}>
          <Copy className="size-3.5" /> Salin prompt gambar
        </Button>
        <Button size="sm" loading={upload.isPending} onClick={() => fileInput.current?.click()}>
          <Upload className="size-3.5" /> {character.sheet_url ? "Ganti gambar" : "Unggah gambar tokoh"}
        </Button>
        <input
          ref={fileInput}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) upload.mutate(file);
          }}
        />
      </div>
      {upload.isError ? <p className="text-[11px] text-rose-300">{apiErrorMessage(upload.error)}</p> : null}
    </div>
  );
}

function VideoStatus({
  episode,
  retrying,
  onRetry,
}: {
  episode: FilmPack["episode"];
  retrying: boolean;
  onRetry: () => void;
}) {
  switch (episode.video_status) {
    case "assembling":
      return <p className="text-xs text-teal-200">Karyawan sedang merakit video dan suara narator…</p>;
    case "uploading":
      return <p className="text-xs text-teal-200">Sedang diunggah ke YouTube…</p>;
    case "retrying":
      return (
        <p className="text-xs text-amber-300">
          Gagal sementara ({episode.video_error}). Karyawan akan mencoba lagi otomatis dalam 10 menit.
        </p>
      );
    case "published":
      return episode.youtube_video_id ? (
        <p className="text-xs text-emerald-300">
          Sudah di YouTube:{" "}
          <a
            className="underline"
            href={`https://youtu.be/${episode.youtube_video_id}`}
            target="_blank"
            rel="noreferrer"
          >
            Tonton di YouTube
          </a>
          {episode.youtube_privacy === "private" ? " (masih Private sampai audit YouTube disetujui)" : null}
        </p>
      ) : null;
    case "failed":
      return (
        <div className="space-y-1.5">
          <p className="text-xs text-rose-300">Video gagal dirakit/diunggah: {episode.video_error}</p>
          {episode.status === "clips_complete" ? (
            <Button size="sm" variant="outline" loading={retrying} onClick={onRetry}>
              <RefreshCw className="size-3.5" /> Rakit &amp; unggah lagi
            </Button>
          ) : null}
        </div>
      );
    default:
      return null;
  }
}

export function FilmFlowPack({ episodeId }: { episodeId: string }) {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const pack = useQuery({
    queryKey: ["film-pack", episodeId],
    queryFn: () => get<FilmPack>(`/films/episodes/${episodeId}/pack`),
    refetchInterval: (query) => {
      const data = query.state.data;
      const working = data && ["assembling", "uploading", "retrying"].includes(data.episode.video_status);
      return working || data?.shots.some((shot) => shot.frame_pending) ? 10000 : false;
    },
  });
  const detail = useQuery({
    queryKey: ["film-episode", episodeId],
    queryFn: () => get<FilmEpisode>(`/films/episodes/${episodeId}`),
  });
  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["film-pack", episodeId] }),
      queryClient.invalidateQueries({ queryKey: ["film-episode", episodeId] }),
      queryClient.invalidateQueries({ queryKey: ["film-today"] }),
      queryClient.invalidateQueries({ queryKey: ["film-series"] }),
    ]);
  };
  const pictures = useMutation({
    mutationFn: () => post<{ queued: number }>(`/films/episodes/${episodeId}/pictures`),
    onSuccess: async (result) => {
      toast({ title: "Gambar diantre", description: `${result.queued} gambar dikirim ke laptop.`, tone: "success" });
      await refresh();
    },
    onError: (error) => toast({ title: "Gagal mengantre gambar", description: apiErrorMessage(error), tone: "error" }),
  });

  const publish = useMutation({
    mutationFn: () => post(`/films/episodes/${episodeId}/publish`),
    onSuccess: async () => {
      toast({ title: "Karyawan mulai lagi", description: "Video dirakit dan diunggah ulang.", tone: "success" });
      await refresh();
    },
    onError: (error) => toast({ title: "Belum bisa diulang", description: apiErrorMessage(error), tone: "error" }),
  });

  const data = pack.data;
  if (pack.isPending) return <p className="py-10 text-center text-xs text-slate-500">Memuat paket Flow…</p>;
  if (!data) return <p className="py-10 text-center text-xs text-rose-300">{apiErrorMessage(pack.error)}</p>;

  const frameCast = data.characters.filter((character) => character.kind === "frame");
  const todayIds = new Set(data.today);
  const todayShots = data.shots.filter((shot) => todayIds.has(shot.id));
  const otherShots = data.shots.filter((shot) => !todayIds.has(shot.id));
  const detailShots = new Map((detail.data?.shots ?? []).map((shot) => [shot.id, shot]));
  const percent = data.progress.total ? (data.progress.done / data.progress.total) * 100 : 0;
  const render = (shot: FilmPackShot, today: boolean) => (
    <ShotCard
      key={shot.id}
      pack={shot}
      shot={detailShots.get(shot.id)}
      today={today}
      pictures={data.pictures}
      refresh={refresh}
    />
  );

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title={`Episode ${data.episode.number}: ${data.episode.title}`}
          description={`Klip ${data.progress.done}/${data.progress.total}`}
          action={
            data.pictures ? (
              <Button size="sm" variant="outline" loading={pictures.isPending} onClick={() => pictures.mutate()}>
                <Brush className="size-3.5" /> Gambar yang belum jadi
              </Button>
            ) : undefined
          }
        />
        <div className="space-y-2 p-5 pt-3">
          <Progress value={percent} />
          <VideoStatus episode={data.episode} retrying={publish.isPending} onRetry={() => publish.mutate()} />
        </div>
      </Card>
      {frameCast.length ? (
        <section className="space-y-2">
          <h2 className="text-xs font-semibold text-white">Tokoh</h2>
          <p className="text-[11px] text-slate-400">
            Pakai gambar yang sama di setiap adegan Ingredients to Video, supaya Umar dan Kakek selalu terlihat sama.
          </p>
          <div className="grid gap-2 md:grid-cols-2">
            {frameCast.map((character) => (
              <CharacterCard key={character.id} character={character} refresh={refresh} />
            ))}
          </div>
        </section>
      ) : null}
      {todayShots.length ? (
        <section className="space-y-2">
          <h2 className="text-xs font-semibold text-white">Jatah hari ini</h2>
          {todayShots.map((shot) => render(shot, true))}
        </section>
      ) : null}
      <section className="space-y-2">
        <h2 className="text-xs font-semibold text-white">{todayShots.length ? "Semua adegan" : "Adegan"}</h2>
        {otherShots.map((shot) => render(shot, false))}
      </section>
    </div>
  );
}
