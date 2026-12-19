"use client";

// Film Sirah: series list with the episode plan, script approval and the daily Flow pack.
// Static export friendly: one route, the episode comes from `?episode=<id>`.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowLeft, ArrowUp, Check, Lock, Pencil, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { FilmFlowPack } from "@/components/film-flow-pack";
import { FilmScriptReview } from "@/components/film-script-review";
import { useBusiness, useToast } from "@/components/providers";
import { Badge, Button, Card, CardHeader, Input, PageHeader, Progress, Textarea } from "@/components/ui";
import { del, get, patch, post } from "@/lib/api";
import type {
  FilmEpisode,
  FilmEpisodeSummary,
  FilmPlan,
  FilmPlanItem,
  FilmSeries,
  FilmToday,
} from "@/lib/film-types";
import { apiErrorMessage } from "@/lib/utils";

const POLL_MS = 10000;

function EpisodeBadge({ episode }: { episode: FilmEpisodeSummary }) {
  switch (episode.status) {
    case "drafting":
      return <Badge tone="info">Sedang ditulis…</Badge>;
    case "draft_failed":
      return <Badge tone="danger">Gagal ditulis</Badge>;
    case "needs_approval":
      return <Badge tone="warning">Perlu disetujui</Badge>;
    case "approved":
    case "clips_complete":
      return (
        <Badge tone={episode.status === "clips_complete" ? "success" : "accent"}>
          {episode.clips_done}/{episode.shots_total}
        </Badge>
      );
    default:
      return <Badge>{episode.status}</Badge>;
  }
}

function TodayStrip({ businessId }: { businessId: string }) {
  const today = useQuery({
    queryKey: ["film-today", businessId],
    queryFn: () => get<FilmToday>(`/films/today?business_id=${businessId}`),
  });
  const shots = today.data?.shots ?? [];
  if (!shots.length) return null;
  const done = shots.filter((shot) => shot.clip_url).length;
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-3 p-4 text-xs text-slate-300">
        <span className="font-semibold text-white">Jatah hari ini</span>
        <span>
          {done}/{shots.length} klip terunggah
        </span>
        <div className="flex flex-wrap gap-1.5">
          {shots.map((shot) => (
            <Link
              key={shot.id}
              href={`/films?episode=${shot.episode_id}`}
              className={`rounded-md border px-2 py-0.5 text-[11px] ${
                shot.clip_url
                  ? "border-emerald-400/25 text-emerald-200"
                  : "border-white/12 text-slate-300 hover:bg-white/5"
              }`}
            >
              Ep {shot.episode_number} · adegan {shot.number}
            </Link>
          ))}
        </div>
      </div>
    </Card>
  );
}

type ItemFields = { title: string; era: string; summary: string; source_book: string };

function ItemForm({
  initial,
  submitLabel,
  busy,
  onSubmit,
  onCancel,
}: {
  initial: ItemFields;
  submitLabel: string;
  busy: boolean;
  onSubmit: (fields: ItemFields) => void;
  onCancel: () => void;
}) {
  const [fields, setFields] = useState(initial);
  const set = (name: keyof ItemFields) => (value: string) => setFields((current) => ({ ...current, [name]: value }));
  return (
    <div className="space-y-2 rounded-lg border border-white/8 p-2.5">
      <Input value={fields.title} onChange={(e) => set("title")(e.target.value)} placeholder="Judul" aria-label="Judul" />
      <Input value={fields.era} onChange={(e) => set("era")(e.target.value)} placeholder="Masa / era" aria-label="Masa / era" />
      <Textarea rows={2} value={fields.summary} onChange={(e) => set("summary")(e.target.value)} placeholder="Ringkasan" aria-label="Ringkasan" />
      <Input value={fields.source_book} onChange={(e) => set("source_book")(e.target.value)} placeholder="Rujukan kitab" aria-label="Rujukan kitab" />
      <div className="flex gap-2">
        <Button size="sm" loading={busy} disabled={!fields.title.trim()} onClick={() => onSubmit(fields)}>
          {submitLabel}
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Batal
        </Button>
      </div>
    </div>
  );
}

const emptyItem: ItemFields = { title: "", era: "", summary: "", source_book: "" };

function PlanPanel({
  series,
  plan,
  episodes,
}: {
  series: FilmSeries;
  plan: FilmPlan | undefined;
  episodes: FilmEpisodeSummary[];
}) {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<string | null>(null);
  const [addingAfter, setAddingAfter] = useState<number | null>(null);
  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["film-series"] }),
      queryClient.invalidateQueries({ queryKey: ["film-plan", series.id] }),
    ]);
  };
  const failed = (title: string) => (error: unknown) =>
    toast({ title, description: apiErrorMessage(error), tone: "error" });
  const write = useMutation({
    mutationFn: () => post(`/films/series/${series.id}/plan`),
    onSuccess: refresh,
    onError: failed("Gagal menyusun daftar"),
  });
  const approve = useMutation({
    mutationFn: () => post(`/films/series/${series.id}/plan/approve`),
    onSuccess: async () => {
      toast({ title: "Daftar episode disetujui", tone: "success" });
      await refresh();
    },
    onError: async (error) => {
      toast({ title: "Belum bisa disetujui", description: apiErrorMessage(error), tone: "error" });
      await refresh();
    },
  });
  const next = useMutation({
    mutationFn: () => post(`/films/series/${series.id}/next-episode`),
    onSuccess: refresh,
    onError: failed("Belum bisa membuat episode"),
  });
  const edit = useMutation({
    mutationFn: ({ id, fields }: { id: string; fields: ItemFields }) => patch(`/films/plan-items/${id}`, fields),
    onSuccess: async () => {
      setEditing(null);
      await refresh();
    },
    onError: failed("Gagal menyimpan"),
  });
  const add = useMutation({
    mutationFn: ({ after, fields }: { after: number; fields: ItemFields }) =>
      post(`/films/series/${series.id}/plan-items`, { after_position: after, ...fields }),
    onSuccess: async () => {
      setAddingAfter(null);
      await refresh();
    },
    onError: failed("Gagal menambah"),
  });
  const remove = useMutation({
    mutationFn: (id: string) => del(`/films/plan-items/${id}`),
    onSuccess: refresh,
    onError: failed("Gagal menghapus"),
  });
  const move = useMutation({
    mutationFn: ({ id, position }: { id: string; position: number }) =>
      post(`/films/plan-items/${id}/move`, { position }),
    onSuccess: refresh,
    onError: failed("Gagal memindahkan"),
  });

  const status = series.plan_status;
  const items = plan?.items ?? [];
  const inUse = items.some((item) => item.episode_id);
  const busyEpisode = episodes.some((ep) => ep.status === "drafting" || ep.status === "needs_approval");
  const hasUnplanned = items.some((item) => !item.episode_id);
  const canWrite = !inUse && status !== "drafting" && status !== "draft_failed";

  return (
    <div className="space-y-3 rounded-xl border border-white/8 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-xs font-semibold text-white">Daftar episode</h3>
        {status === "drafting" ? <Badge tone="info">Sedang disusun…</Badge> : null}
        {status === "needs_approval" ? <Badge tone="warning">Perlu disetujui</Badge> : null}
        {status === "approved" ? <Badge tone="success">Disetujui</Badge> : null}
        {canWrite ? (
          <Button
            size="sm"
            variant={status === "none" ? "primary" : "ghost"}
            loading={write.isPending}
            onClick={() => write.mutate()}
          >
            {status === "none" ? "Susun daftar episode" : "Susun ulang"}
          </Button>
        ) : null}
      </div>

      {status === "draft_failed" ? (
        <div className="flex flex-wrap items-center gap-2 text-xs text-rose-300">
          <span>{series.plan_error || "Daftar episode gagal disusun."}</span>
          <Button size="sm" variant="outline" loading={write.isPending} onClick={() => write.mutate()}>
            Coba lagi
          </Button>
        </div>
      ) : null}

      {items.length ? (
        <ol className="space-y-1.5">
          {items.map((item: FilmPlanItem, index) => {
            const locked = Boolean(item.episode_id);
            return (
              <li key={item.id} className="space-y-1.5">
                {editing === item.id ? (
                  <ItemForm
                    initial={{ title: item.title, era: item.era, summary: item.summary, source_book: item.source_book }}
                    submitLabel="Simpan"
                    busy={edit.isPending}
                    onSubmit={(fields) => edit.mutate({ id: item.id, fields })}
                    onCancel={() => setEditing(null)}
                  />
                ) : (
                  <div className="flex items-start gap-2 rounded-lg border border-white/6 p-2 text-xs text-slate-300">
                    <span className="w-6 shrink-0 font-mono text-teal-200">{item.position}</span>
                    <div className="min-w-0 flex-1">
                      <p className="font-medium text-white">
                        {item.title} {item.era ? <span className="font-normal text-slate-500">· {item.era}</span> : null}
                      </p>
                      <p className="text-slate-400">{item.summary}</p>
                      <p className="text-[10px] text-slate-500">{item.source_book}</p>
                    </div>
                    {locked ? (
                      <Lock role="img" className="mt-0.5 size-3.5 shrink-0 text-slate-500" aria-label="Terkunci" />
                    ) : (
                      <div className="flex shrink-0 gap-0.5">
                        <Button
                          size="icon"
                          variant="ghost"
                          className="size-7"
                          aria-label="Naik"
                          disabled={index === 0 || items[index - 1].episode_id !== null || move.isPending}
                          onClick={() => move.mutate({ id: item.id, position: item.position - 1 })}
                        >
                          <ArrowUp className="size-3.5" />
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          className="size-7"
                          aria-label="Turun"
                          disabled={index === items.length - 1 || move.isPending}
                          onClick={() => move.mutate({ id: item.id, position: item.position + 1 })}
                        >
                          <ArrowDown className="size-3.5" />
                        </Button>
                        <Button size="icon" variant="ghost" className="size-7" aria-label="Sunting" onClick={() => setEditing(item.id)}>
                          <Pencil className="size-3.5" />
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          className="size-7"
                          aria-label="Tambah setelah"
                          onClick={() => setAddingAfter(item.position)}
                        >
                          <Plus className="size-3.5" />
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          className="size-7"
                          aria-label="Hapus"
                          disabled={remove.isPending}
                          onClick={() => {
                            if (window.confirm(`Hapus "${item.title}" dari daftar?`)) remove.mutate(item.id);
                          }}
                        >
                          <Trash2 className="size-3.5" />
                        </Button>
                      </div>
                    )}
                  </div>
                )}
                {addingAfter === item.position ? (
                  <ItemForm
                    initial={emptyItem}
                    submitLabel="Tambah"
                    busy={add.isPending}
                    onSubmit={(fields) => add.mutate({ after: item.position, fields })}
                    onCancel={() => setAddingAfter(null)}
                  />
                ) : null}
              </li>
            );
          })}
        </ol>
      ) : status === "none" ? (
        <p className="text-xs text-slate-500">Belum ada daftar. Susun daftar episode dulu.</p>
      ) : null}

      {status === "needs_approval" ? (
        <div className="space-y-1.5">
          <p className="text-xs text-amber-200">Periksa urutan dan isinya bersama ustadz.</p>
          <Button loading={approve.isPending} onClick={() => approve.mutate()}>
            <Check className="size-4" /> Setujui daftar episode
          </Button>
        </div>
      ) : null}

      {status === "approved" && !busyEpisode && hasUnplanned ? (
        <Button variant="outline" loading={next.isPending} onClick={() => next.mutate()}>
          Episode berikutnya
        </Button>
      ) : null}
    </div>
  );
}

function EpisodeCards({ episodes }: { episodes: FilmEpisodeSummary[] }) {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const retry = useMutation({
    mutationFn: (id: string) => post(`/films/episodes/${id}/regenerate`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["film-series"] }),
    onError: (error) => toast({ title: "Gagal mengulang", description: apiErrorMessage(error), tone: "error" }),
  });
  if (!episodes.length) return null;
  return (
    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      {episodes.map((episode) => (
        <div key={episode.id} className="space-y-2 rounded-xl border border-white/8 p-3 text-xs text-slate-300">
          <Link href={`/films?episode=${episode.id}`} className="block font-medium text-white hover:text-teal-200">
            Episode {episode.number}: {episode.title}
          </Link>
          <EpisodeBadge episode={episode} />
          {episode.status === "approved" || episode.status === "clips_complete" ? (
            <Progress value={episode.shots_total ? (episode.clips_done / episode.shots_total) * 100 : 0} />
          ) : null}
          {episode.status === "draft_failed" ? <EpisodeError id={episode.id} onRetry={() => retry.mutate(episode.id)} busy={retry.isPending} /> : null}
        </div>
      ))}
    </div>
  );
}

function EpisodeError({ id, onRetry, busy }: { id: string; onRetry: () => void; busy: boolean }) {
  const detail = useQuery({
    queryKey: ["film-episode", id],
    queryFn: () => get<FilmEpisode>(`/films/episodes/${id}`),
  });
  return (
    <div className="space-y-1.5">
      <p className="text-[11px] text-rose-300">{detail.data?.error || "Naskah gagal ditulis."}</p>
      <Button size="sm" variant="outline" loading={busy} onClick={onRetry}>
        Coba lagi
      </Button>
    </div>
  );
}

function AutoApproveSwitch({ series }: { series: FilmSeries }) {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const toggle = useMutation({
    mutationFn: (on: boolean) => patch<FilmSeries>(`/films/series/${series.id}`, { auto_approve: on }),
    onSuccess: async (updated) => {
      toast({
        title: updated.auto_approve ? "Persetujuan otomatis menyala" : "Persetujuan otomatis mati",
        description: updated.auto_approve
          ? "Karyawan pemeriksa menyetujui naskah yang lolos."
          : "Setiap naskah menunggu persetujuan Anda.",
        tone: "success",
      });
      await queryClient.invalidateQueries({ queryKey: ["film-series"] });
    },
    onError: (error) => toast({ title: "Gagal mengubah", description: apiErrorMessage(error), tone: "error" }),
  });
  return (
    <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
      <input
        type="checkbox"
        className="size-4 accent-teal-400"
        checked={series.auto_approve}
        disabled={toggle.isPending}
        onChange={(event) => toggle.mutate(event.target.checked)}
      />
      Persetujuan otomatis
    </label>
  );
}

function SeriesSection({ series }: { series: FilmSeries }) {
  const episodes = series.episodes ?? [];
  const plan = useQuery({
    queryKey: ["film-plan", series.id, series.plan_status],
    queryFn: () => get<FilmPlan>(`/films/series/${series.id}/plan`),
    enabled: series.plan_status !== "none",
  });
  return (
    <Card>
      <CardHeader
        title={series.title}
        description={
          series.auto_approve
            ? "Naskah diperiksa karyawan sampai 3 putaran; yang lolos langsung disetujui."
            : "Setiap naskah menunggu persetujuan Anda."
        }
        action={<AutoApproveSwitch series={series} />}
      />
      <div className="space-y-3 p-5">
        <PlanPanel series={series} plan={plan.data} episodes={episodes} />
        <EpisodeCards episodes={episodes} />
      </div>
    </Card>
  );
}

function SeriesList() {
  const { businessId } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [title, setTitle] = useState("");
  const series = useQuery({
    queryKey: ["film-series", businessId],
    queryFn: () => get<FilmSeries[]>(`/films/series?business_id=${businessId}`),
    enabled: Boolean(businessId),
    refetchInterval: (query) =>
      query.state.data?.some(
        (s) => s.plan_status === "drafting" || s.episodes?.some((e) => e.status === "drafting"),
      )
        ? POLL_MS
        : false,
  });
  const create = useMutation({
    mutationFn: () => post<FilmSeries>("/films/series", { business_id: businessId, title: title.trim() }),
    onSuccess: async () => {
      setTitle("");
      await queryClient.invalidateQueries({ queryKey: ["film-series"] });
    },
    onError: (error) => toast({ title: "Gagal membuat seri", description: apiErrorMessage(error), tone: "error" }),
  });

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Film anak"
        title="Film Sirah"
        description="Siapkan daftar episode, setujui naskah bersama ustadz, lalu buat klip harian di Google Flow."
      />
      {businessId ? <TodayStrip businessId={businessId} /> : null}
      {series.isError ? <p className="text-xs text-rose-300">{apiErrorMessage(series.error)}</p> : null}
      {series.data?.map((item) => <SeriesSection key={item.id} series={item} />)}
      {series.data && !series.data.length ? <p className="text-xs text-slate-500">Belum ada seri film.</p> : null}
      <Card>
        <div className="flex flex-wrap items-center gap-2 p-4">
          <Input
            className="max-w-sm"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="Judul seri baru"
            aria-label="Judul seri baru"
          />
          <Button loading={create.isPending} disabled={!title.trim() || !businessId} onClick={() => create.mutate()}>
            <Plus className="size-4" /> Buat seri
          </Button>
        </div>
      </Card>
    </div>
  );
}

function EpisodeView({ episodeId }: { episodeId: string }) {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const episode = useQuery({
    queryKey: ["film-episode", episodeId],
    queryFn: () => get<FilmEpisode>(`/films/episodes/${episodeId}`),
    refetchInterval: (query) => (query.state.data?.status === "drafting" ? POLL_MS : false),
  });
  const retry = useMutation({
    mutationFn: () => post(`/films/episodes/${episodeId}/regenerate`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["film-episode", episodeId] }),
    onError: (error) => toast({ title: "Gagal mengulang", description: apiErrorMessage(error), tone: "error" }),
  });
  const data = episode.data;

  let body;
  if (episode.isPending) {
    body = <p className="py-10 text-center text-xs text-slate-500">Memuat episode…</p>;
  } else if (!data) {
    body = <p className="py-10 text-center text-xs text-rose-300">{apiErrorMessage(episode.error)}</p>;
  } else if (data.status === "drafting") {
    body = <p className="py-10 text-center text-xs text-slate-400">Sedang ditulis…</p>;
  } else if (data.status === "draft_failed") {
    body = (
      <div className="space-y-2 py-6">
        <p className="text-xs text-rose-300">{data.error || "Naskah gagal ditulis."}</p>
        <Button variant="outline" loading={retry.isPending} onClick={() => retry.mutate()}>
          Coba lagi
        </Button>
      </div>
    );
  } else if (data.status === "needs_approval") {
    body = <FilmScriptReview episode={data} />;
  } else if (data.status === "approved" || data.status === "clips_complete") {
    body = <FilmFlowPack episodeId={episodeId} />;
  } else {
    body = <p className="py-10 text-center text-xs text-slate-400">Status episode: {data.status}</p>;
  }

  return (
    <div className="space-y-4">
      <Link href="/films" className="inline-flex items-center gap-1 text-xs text-teal-300 hover:underline">
        <ArrowLeft className="size-3.5" /> Semua seri
      </Link>
      {body}
    </div>
  );
}

function FilmsContent() {
  const episodeId = useSearchParams().get("episode");
  return episodeId ? <EpisodeView episodeId={episodeId} /> : <SeriesList />;
}

export default function FilmsPage() {
  return (
    <Suspense fallback={<div className="py-20 text-center text-xs text-slate-500">Memuat Film Sirah…</div>}>
      <FilmsContent />
    </Suspense>
  );
}
