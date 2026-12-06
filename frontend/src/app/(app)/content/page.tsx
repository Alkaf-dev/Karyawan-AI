"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  CalendarDays,
  Clapperboard,
  FileText,
  Image as ImageIcon,
  Lightbulb,
  ListChecks,
  Plus,
  RotateCcw,
  Sparkles,
  Wand2,
} from "lucide-react";
import { useMemo, useState } from "react";

import { LocalRenderPanel } from "@/components/local-render-panel";
import { ShortsPanel } from "@/components/shorts-panel";
import { useBusiness, useToast } from "@/components/providers";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  LoadingCard,
  Modal,
  PageHeader,
  Select,
  StatCard,
  StatusBadge,
  Tabs,
  Textarea,
} from "@/components/ui";
import { get, post } from "@/lib/api";
import type {
  AutopilotState,
  CalendarItem,
  ContentCalendar,
  ContentIdea,
  ContentProject,
  MediaAsset,
  SpeechCapabilities,
  WorkflowRun,
} from "@/lib/types";
import { apiErrorMessage, currentMonth, formatDate, timeAgo } from "@/lib/utils";

type TabKey = "projects" | "ideas" | "calendar" | "autopilot";

type Script = {
  id: string;
  version: number;
  title: string;
  hook: string;
  body: string;
  cta: string;
  word_count: number;
  fact_check_status: string;
  created_at: string;
};

type Review = {
  id: string;
  review_type: string;
  status: string;
  score: string | null;
  findings: { issue?: string; detail?: string; severity?: string }[];
  notes: string;
  created_at: string;
};

const contentTypes = [
  ["video_long", "Long-form video"],
  ["video_short", "Short video"],
  ["article", "Article"],
  ["newsletter", "Newsletter"],
  ["podcast", "Podcast"],
  ["carousel", "Carousel"],
];

const platformOptions = ["youtube", "tiktok", "instagram", "x", "linkedin", "pinterest", "facebook"];
const autopilotPlatforms = platformOptions.filter((platform) => platform !== "linkedin");

export default function ContentPage() {
  const { businessId, business } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<TabKey>("projects");
  const [projectOpen, setProjectOpen] = useState(false);
  const [workspaceId, setWorkspaceId] = useState<string | null>(null);
  const [ideaOpen, setIdeaOpen] = useState(false);
  const [scriptOpen, setScriptOpen] = useState(false);
  const [calendarOpen, setCalendarOpen] = useState(false);
  const [calendarId, setCalendarId] = useState<string | null>(null);
  const [form, setForm] = useState({
    title: "",
    description: "",
    content_type: "video_long",
    platforms: ["youtube"],
    objective: "",
    target_audience: "",
  });
  const [ideaForm, setIdeaForm] = useState({ topic: "", platform: "youtube", count: 5 });
  const [scriptForm, setScriptForm] = useState({ language: "en", duration_minutes: 8, tone: "" });
  const [calendarForm, setCalendarForm] = useState({
    month: currentMonth(),
    platform: "youtube",
    posts_per_week: 3,
    topics: "",
  });
  const [autopilotOpen, setAutopilotOpen] = useState(false);
  const [autopilotForm, setAutopilotForm] = useState({
    topic: "",
    objective: "",
    target_audience: "",
    platforms: ["youtube", "tiktok"],
    content_type: "video_short",
    language: "en",
    duration_minutes: 1,
    tone: "",
    aspect_ratio: "9:16",
    generate_seo: true,
    generate_thumbnail: true,
    generate_voiceover: true,
    render_video: true,
    media_prompt: "",
    scheduled_at: "",
    auto_publish: false,
  });

  const projects = useQuery({
    queryKey: ["content-projects", businessId],
    queryFn: () => get<ContentProject[]>(`/businesses/${businessId}/content/projects`),
    enabled: Boolean(businessId),
  });
  const ideas = useQuery({
    queryKey: ["content-ideas", businessId],
    queryFn: () => get<ContentIdea[]>(`/businesses/${businessId}/content/ideas`),
    enabled: Boolean(businessId),
  });
  const calendars = useQuery({
    queryKey: ["content-calendars", businessId],
    queryFn: () => get<ContentCalendar[]>(`/businesses/${businessId}/content/calendars`),
    enabled: Boolean(businessId),
  });
  const media = useQuery({
    queryKey: ["media-capabilities"],
    queryFn: () => get<SpeechCapabilities>("/media/capabilities"),
  });
  const autopilotRuns = useQuery({
    queryKey: ["autopilot-runs", businessId],
    queryFn: () => get<WorkflowRun[]>(`/businesses/${businessId}/autopilot/runs`),
    enabled: Boolean(businessId),
    refetchInterval: 5000,
  });
  const activeProject = (projects.data ?? []).find((project) => project.id === workspaceId);
  const scripts = useQuery({
    queryKey: ["content-scripts", workspaceId],
    queryFn: () => get<Script[]>(`/content/projects/${workspaceId}/scripts`),
    enabled: Boolean(workspaceId),
  });
  const reviews = useQuery({
    queryKey: ["content-reviews", workspaceId],
    queryFn: () => get<Review[]>(`/content/projects/${workspaceId}/reviews`),
    enabled: Boolean(workspaceId),
  });
  const assets = useQuery({
    queryKey: ["content-assets", workspaceId],
    queryFn: () => get<MediaAsset[]>(`/content/projects/${workspaceId}/assets`),
    enabled: Boolean(workspaceId),
  });
  const calendarItems = useQuery({
    queryKey: ["calendar-items", calendarId],
    queryFn: () => get<CalendarItem[]>(`/content/calendars/${calendarId}/items`),
    enabled: Boolean(calendarId),
  });

  const projectIdeas = useMemo(
    () => (ideas.data ?? []).filter((idea) => !workspaceId || idea.project_id === workspaceId),
    [ideas.data, workspaceId],
  );

  const createProject = useMutation({
    mutationFn: () => post<ContentProject>(`/businesses/${businessId}/content/projects`, form),
    onSuccess: async (project) => {
      toast({ title: "Content project created", tone: "success" });
      setProjectOpen(false);
      setForm({
        title: "",
        description: "",
        content_type: "video_long",
        platforms: ["youtube"],
        objective: "",
        target_audience: "",
      });
      await queryClient.invalidateQueries({ queryKey: ["content-projects", businessId] });
      setWorkspaceId(project.id);
      setProjectOpen(false);
    },
    onError: (error) =>
      toast({ title: "Could not create project", description: apiErrorMessage(error), tone: "error" }),
  });

  const generateIdeas = useMutation({
    mutationFn: () =>
      post<ContentIdea[]>(`/content/projects/${workspaceId}/ideas/generate`, ideaForm),
    onSuccess: async (created) => {
      toast({
        title: `${created.length} ideas generated`,
        tone: "success",
      });
      setIdeaOpen(false);
      setIdeaForm({ topic: "", platform: "youtube", count: 5 });
      await queryClient.invalidateQueries({ queryKey: ["content-ideas", businessId] });
    },
    onError: (error) =>
      toast({ title: "Idea generation failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const generateScript = useMutation({
    mutationFn: () =>
      post<Script>(`/content/projects/${workspaceId}/script/generate`, scriptForm),
    onSuccess: async (script) => {
      toast({
        title: `Script v${script.version} ready`,
        description: `${script.word_count} words · fact-check ${script.fact_check_status}`,
        tone: "success",
      });
      setScriptOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["content-scripts", workspaceId] });
    },
    onError: (error) =>
      toast({ title: "Script generation failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const runQa = useMutation({
    mutationFn: () =>
      post<Review[]>(`/content/projects/${workspaceId}/qa`, {
        review_types: ["quality", "compliance"],
      }),
    onSuccess: async (result) => {
      toast({
        title: "QA completed",
        description: `${result.length} review${result.length === 1 ? "" : "s"} recorded.`,
        tone: "success",
      });
      await queryClient.invalidateQueries({ queryKey: ["content-reviews", workspaceId] });
    },
    onError: (error) =>
      toast({ title: "QA failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const generateThumbnail = useMutation({
    mutationFn: () => post<MediaAsset>(`/content/projects/${workspaceId}/thumbnail`, {}),
    onSuccess: async () => {
      toast({ title: "Thumbnail asset created", tone: "success" });
      await queryClient.invalidateQueries({ queryKey: ["content-assets", workspaceId] });
    },
    onError: (error) =>
      toast({ title: "Thumbnail failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const generateCalendar = useMutation({
    mutationFn: () =>
      post<ContentCalendar>(`/businesses/${businessId}/content/calendars/generate`, {
        month: calendarForm.month,
        platform: calendarForm.platform,
        posts_per_week: Number(calendarForm.posts_per_week),
        topics: calendarForm.topics
          .split("\n")
          .map((item) => item.trim())
          .filter(Boolean),
      }),
    onSuccess: async (calendar) => {
      toast({ title: "Calendar generated", description: `${calendar.month} · ${calendar.name}`, tone: "success" });
      setCalendarOpen(false);
      setCalendarId(calendar.id);
      await queryClient.invalidateQueries({ queryKey: ["content-calendars", businessId] });
    },
    onError: (error) =>
      toast({ title: "Calendar failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const runAutopilot = useMutation({
    mutationFn: () =>
      post<WorkflowRun>(`/businesses/${businessId}/autopilot/runs`, {
        ...autopilotForm,
        media_prompt: autopilotForm.media_prompt || null,
        duration_minutes: Number(autopilotForm.duration_minutes),
        scheduled_at: autopilotForm.scheduled_at
          ? new Date(autopilotForm.scheduled_at).toISOString()
          : null,
      }),
    onSuccess: async (run) => {
      const state = (run.state ?? {}) as AutopilotState;
      toast({
        title:
          run.status === "awaiting_approval"
            ? "Autopilot paused for approval"
            : run.status === "failed"
              ? "Autopilot needs attention"
              : "Autopilot started",
        description: state.message || run.error || "The production pipeline is running.",
        tone: run.status === "failed" ? "error" : "success",
      });
      setAutopilotOpen(false);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["autopilot-runs", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["content-projects", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["content-ideas", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["social-posts", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["approvals"] }),
      ]);
    },
    onError: (error) =>
      toast({ title: "Autopilot could not start", description: apiErrorMessage(error), tone: "error" }),
  });

  const retryAutopilot = useMutation({
    mutationFn: (runId: string) => post<WorkflowRun>(`/autopilot/runs/${runId}/retry`),
    onSuccess: async () => {
      toast({ title: "Autopilot retried", tone: "success" });
      await queryClient.invalidateQueries({ queryKey: ["autopilot-runs", businessId] });
    },
    onError: (error) =>
      toast({ title: "Retry failed", description: apiErrorMessage(error), tone: "error" }),
  });

  if (!businessId) {
    return (
      <Card>
        <EmptyState
          icon={<Clapperboard className="size-5" />}
          title="Select a business first"
          description="The studio creates content for the active business."
        />
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Content engine"
        title="Content studio"
        description={`Plan, write, and review content for ${business?.name ?? "this business"}. Generation requires a configured AI provider and budget.`}
        actions={
          <>
            <Button variant="secondary" onClick={() => setCalendarOpen(true)}>
              <CalendarDays className="size-4" /> Generate calendar
            </Button>
            <Button variant="secondary" onClick={() => setAutopilotOpen(true)}>
              <Bot className="size-4" /> Run autopilot
            </Button>
            <Button onClick={() => setProjectOpen(true)}>
              <Plus className="size-4" /> New project
            </Button>
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Projects" value={projects.data?.length ?? "—"} icon={<Clapperboard className="size-4" />} tone="accent" />
        <StatCard label="Ideas" value={ideas.data?.length ?? "—"} icon={<Lightbulb className="size-4" />} />
        <StatCard label="Calendars" value={calendars.data?.length ?? "—"} icon={<CalendarDays className="size-4" />} />
        <StatCard
          label="Media render"
          value={media.data?.ffmpeg_available ? "Ready" : "Unavailable"}
          hint={
            media.data
              ? media.data.ffmpeg_available
                ? "FFmpeg detected"
                : "Install FFmpeg to render video"
              : "Checking toolchain"
          }
          icon={<ImageIcon className="size-4" />}
          tone={media.data?.ffmpeg_available ? "accent" : "warning"}
        />
      </div>

      <Tabs
        tabs={[
          { value: "projects", label: "Projects", count: projects.data?.length },
          { value: "ideas", label: "Ideas", count: ideas.data?.length },
          { value: "calendar", label: "Calendars", count: calendars.data?.length },
          { value: "autopilot", label: "Autopilot", count: autopilotRuns.data?.length },
        ]}
        value={tab}
        onChange={(value) => setTab(value as TabKey)}
      />

      {tab === "projects" ? (
        projects.isPending ? (
          <LoadingCard label="Loading projects" />
        ) : (projects.data ?? []).length === 0 ? (
          <Card>
            <EmptyState
              icon={<Clapperboard className="size-5" />}
              title="No content projects"
              description="Create a project, then generate ideas, scripts, QA reviews, and assets."
              action={
                <Button onClick={() => setProjectOpen(true)}>
                  <Plus className="size-4" /> Create project
                </Button>
              }
            />
          </Card>
        ) : (
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {(projects.data ?? []).map((project) => {
              const count = (ideas.data ?? []).filter((idea) => idea.project_id === project.id).length;
              return (
                <Card key={project.id} className="panel-hover p-5">
                  <div className="flex items-start justify-between gap-3">
                    <span className="flex size-9 items-center justify-center rounded-xl bg-white/5 text-teal-300">
                      {project.content_type.startsWith("video") ? (
                        <Clapperboard className="size-4" />
                      ) : (
                        <FileText className="size-4" />
                      )}
                    </span>
                    <StatusBadge status={project.status} />
                  </div>
                  <h3 className="mt-3 line-clamp-2 text-sm font-semibold text-white">
                    {project.title}
                  </h3>
                  <p className="mt-1 line-clamp-2 min-h-8 text-[11px] leading-relaxed text-slate-400">
                    {project.description || project.objective || "No brief yet."}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-1">
                    <Badge>{project.content_type.replace(/_/g, " ")}</Badge>
                    {(project.platforms ?? []).slice(0, 3).map((platform) => (
                      <Badge key={platform} tone="accent">
                        {platform}
                      </Badge>
                    ))}
                    {count > 0 ? <Badge tone="info">{count} ideas</Badge> : null}
                  </div>
                  <div className="mt-4 flex items-center justify-between border-t border-white/8 pt-3">
                    <span className="text-[10px] text-slate-500">{timeAgo(project.created_at)}</span>
                    <Button size="sm" variant="secondary" onClick={() => setWorkspaceId(project.id)}>
                      Open studio
                    </Button>
                  </div>
                </Card>
              );
            })}
          </div>
        )
      ) : null}

      {tab === "ideas" ? (
        ideas.isPending ? (
          <LoadingCard label="Loading ideas" />
        ) : (ideas.data ?? []).length === 0 ? (
          <Card>
            <EmptyState
              icon={<Lightbulb className="size-5" />}
              title="No ideas yet"
              description="Open a project and generate ideas grounded in its objective."
            />
          </Card>
        ) : (
          <div className="space-y-2">
            {(ideas.data ?? []).map((idea) => (
              <Card key={idea.id} className="p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-xs font-semibold text-white">{idea.title}</h3>
                      <StatusBadge status={idea.status} />
                      <Badge>{idea.search_intent}</Badge>
                      <Badge tone="neutral">{idea.effort_estimate} effort</Badge>
                    </div>
                    {idea.hook ? (
                      <p className="mt-1 text-[11px] italic leading-relaxed text-teal-200/70">
                        “{idea.hook}”
                      </p>
                    ) : null}
                    <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-slate-400">
                      {idea.angle}
                    </p>
                  </div>
                  <span className="shrink-0 text-[10px] text-slate-600">
                    {timeAgo(idea.created_at)}
                  </span>
                </div>
              </Card>
            ))}
          </div>
        )
      ) : null}

      {tab === "calendar" ? (
        calendars.isPending ? (
          <LoadingCard label="Loading calendars" />
        ) : (calendars.data ?? []).length === 0 ? (
          <Card>
            <EmptyState
              icon={<CalendarDays className="size-5" />}
              title="No calendars"
              description="Generate a platform calendar with deterministic scheduling."
              action={<Button onClick={() => setCalendarOpen(true)}>Generate calendar</Button>}
            />
          </Card>
        ) : (
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {(calendars.data ?? []).map((calendar) => (
              <Card key={calendar.id} className="panel-hover p-5">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-white">{calendar.name}</h3>
                  <StatusBadge status={calendar.status} />
                </div>
                <p className="mt-1 text-[10px] text-slate-500">
                  {calendar.month} · created {formatDate(calendar.created_at)}
                </p>
                <Button
                  size="sm"
                  variant="secondary"
                  className="mt-4"
                  onClick={() => setCalendarId(calendar.id)}
                >
                  View schedule
                </Button>
              </Card>
            ))}
          </div>
        )
      ) : null}

      {tab === "autopilot" ? (
        <div className="space-y-4">
          <Card className="p-5">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="max-w-2xl">
                <div className="flex items-center gap-2">
                  <span className="flex size-9 items-center justify-center rounded-xl bg-teal-300/10 text-teal-200">
                    <Bot className="size-4" />
                  </span>
                  <div>
                    <h3 className="text-sm font-semibold text-white">Content autopilot</h3>
                    <p className="text-[11px] text-slate-400">
                      One run creates the idea, script, SEO metadata, thumbnail, voice-over, render, QA,
                      platform drafts, and either schedules publishing or requests approval.
                    </p>
                  </div>
                </div>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  <Badge tone={media.data?.ffmpeg_available ? "success" : "warning"}>
                    FFmpeg {media.data?.ffmpeg_available ? "ready" : "missing"}
                  </Badge>
                  <Badge tone="info">QA gate enforced</Badge>
                  <Badge>Connected accounts auto-selected</Badge>
                </div>
              </div>
              <Button onClick={() => setAutopilotOpen(true)}>
                <Sparkles className="size-4" /> New autopilot run
              </Button>
            </div>
          </Card>

          {autopilotRuns.isPending ? (
            <LoadingCard label="Loading autopilot runs" />
          ) : (autopilotRuns.data ?? []).length === 0 ? (
            <Card>
              <EmptyState
                icon={<Bot className="size-5" />}
                title="No autopilot runs"
                description="Start a run with a topic and target platforms. Drafts appear in Social and approval appears in Approvals."
                action={
                  <Button onClick={() => setAutopilotOpen(true)}>
                    <Sparkles className="size-4" /> Run autopilot
                  </Button>
                }
              />
            </Card>
          ) : (
            <div className="space-y-3">
              {(autopilotRuns.data ?? []).map((run) => {
                const state = (run.state ?? {}) as AutopilotState;
                const steps = state.steps ?? [];
                const warnings = state.warnings ?? [];
                const topic = String((run.input ?? {}).topic ?? "Autopilot run");
                return (
                  <Card key={run.id} className="p-5">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-sm font-semibold text-white">{topic}</h3>
                          <StatusBadge status={run.status} />
                          <Badge tone="neutral">{run.trigger}</Badge>
                          {state.qa_status ? (
                            <Badge tone={state.qa_status === "passed" ? "success" : "danger"}>
                              QA {state.qa_status}
                            </Badge>
                          ) : null}
                          {state.approval_id ? <Badge tone="warning">Approval pending</Badge> : null}
                        </div>
                        <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                          {state.message || run.error || "Processing…"}
                        </p>
                        <p className="mt-1 text-[10px] text-slate-500">
                          Started {timeAgo(run.created_at)}
                          {run.finished_at ? ` · finished ${timeAgo(run.finished_at)}` : ""}
                          {state.social_post_ids?.length
                            ? ` · ${state.social_post_ids.length} platform draft(s)`
                            : ""}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {state.project_id ? (
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => {
                              setWorkspaceId(state.project_id ?? null);
                              setTab("projects");
                            }}
                          >
                            <Clapperboard className="size-3.5" /> Open studio
                          </Button>
                        ) : null}
                        {run.status === "failed" ? (
                          <Button
                            size="sm"
                            variant="outline"
                            loading={retryAutopilot.isPending && retryAutopilot.variables === run.id}
                            onClick={() => retryAutopilot.mutate(run.id)}
                          >
                            <RotateCcw className="size-3.5" /> Retry
                          </Button>
                        ) : null}
                      </div>
                    </div>

                    <div className="mt-4 grid gap-1.5 sm:grid-cols-2 xl:grid-cols-3">
                      {steps.map((step) => (
                        <div
                          key={step.key}
                          className="flex items-start gap-2 rounded-lg border border-white/8 bg-black/20 px-3 py-2"
                        >
                          <span
                            className={`mt-1 size-1.5 shrink-0 rounded-full ${
                              step.status === "completed"
                                ? "bg-emerald-300"
                                : step.status === "failed"
                                  ? "bg-rose-300"
                                  : step.status === "skipped"
                                    ? "bg-amber-300"
                                    : "bg-sky-300"
                            }`}
                          />
                          <div className="min-w-0">
                            <p className="text-[11px] font-medium text-slate-200">{step.label}</p>
                            <p className="truncate text-[10px] text-slate-500">
                              {step.detail || step.status}
                            </p>
                          </div>
                        </div>
                      ))}
                    </div>

                    {warnings.length ? (
                      <div className="mt-3 rounded-lg border border-amber-400/20 bg-amber-400/[0.06] p-3">
                        <p className="text-[10px] font-medium uppercase tracking-[0.12em] text-amber-200/80">
                          Notices
                        </p>
                        {warnings.slice(-4).map((warning, index) => (
                          <p key={index} className="mt-1 text-[10px] leading-relaxed text-amber-100/70">
                            {warning}
                          </p>
                        ))}
                      </div>
                    ) : null}
                  </Card>
                );
              })}
            </div>
          )}
        </div>
      ) : null}

      <Modal
        open={Boolean(workspaceId)}
        onClose={() => setWorkspaceId(null)}
        wide
        title={activeProject?.title ?? "Content workspace"}
        description={activeProject ? `${activeProject.content_type.replace(/_/g, " ")} · ${(activeProject.platforms ?? []).join(", ")}` : undefined}
      >
        {activeProject ? (
          <div className="space-y-5">
            <div className="rounded-lg border border-white/8 bg-black/20 p-3">
              {activeProject.objective ? (
                <p className="text-[11px] leading-relaxed text-slate-300">{activeProject.objective}</p>
              ) : null}
              {activeProject.description ? (
                <p className="mt-1.5 text-[11px] leading-relaxed text-slate-400">
                  {activeProject.description}
                </p>
              ) : null}
              <p className="mt-2 text-[10px] text-slate-500">
                Audience: {activeProject.target_audience || "not specified"}
              </p>
            </div>

            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                onClick={() => {
                  setIdeaForm({ ...ideaForm, topic: activeProject.title });
                  setIdeaOpen(true);
                }}
              >
                <Lightbulb className="size-3.5" /> Generate ideas
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setScriptOpen(true)}>
                <FileText className="size-3.5" /> Generate script
              </Button>
              <Button size="sm" variant="secondary" loading={runQa.isPending} onClick={() => runQa.mutate()}>
                <ListChecks className="size-3.5" /> Run QA
              </Button>
              <Button
                size="sm"
                variant="outline"
                loading={generateThumbnail.isPending}
                onClick={() => generateThumbnail.mutate()}
              >
                <ImageIcon className="size-3.5" /> Thumbnail
              </Button>
            </div>

            <div className="grid gap-4 lg:grid-cols-2">
              <section>
                <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-300">
                  <Lightbulb className="size-3.5" /> Project ideas ({projectIdeas.length})
                </p>
                <div className="max-h-48 space-y-1.5 overflow-y-auto">
                  {projectIdeas.length === 0 ? (
                    <p className="rounded-lg border border-dashed border-white/10 p-3 text-[10px] text-slate-500">
                      No ideas generated for this project.
                    </p>
                  ) : (
                    projectIdeas.map((idea) => (
                      <div key={idea.id} className="rounded-lg border border-white/8 p-2.5">
                        <p className="text-[11px] font-medium text-slate-200">{idea.title}</p>
                        <p className="mt-0.5 line-clamp-2 text-[10px] text-slate-500">{idea.angle}</p>
                      </div>
                    ))
                  )}
                </div>
              </section>

              <section>
                <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-300">
                  <FileText className="size-3.5" /> Scripts ({scripts.data?.length ?? 0})
                </p>
                <div className="max-h-48 space-y-1.5 overflow-y-auto">
                  {scripts.isPending ? (
                    <p className="text-[10px] text-slate-500">Loading…</p>
                  ) : (scripts.data ?? []).length === 0 ? (
                    <p className="rounded-lg border border-dashed border-white/10 p-3 text-[10px] text-slate-500">
                      No scripts yet.
                    </p>
                  ) : (
                    scripts.data!.map((script) => (
                      <details key={script.id} className="rounded-lg border border-white/8 p-2.5">
                        <summary className="cursor-pointer text-[11px] font-medium text-slate-200">
                          v{script.version} · {script.title} · {script.word_count} words
                        </summary>
                        <div className="mt-2 space-y-2 border-t border-white/8 pt-2 text-[10px] leading-relaxed text-slate-400">
                          <p className="text-teal-200/80">Hook: {script.hook}</p>
                          <p className="whitespace-pre-wrap">{script.body}</p>
                          <p>CTA: {script.cta}</p>
                        </div>
                      </details>
                    ))
                  )}
                </div>
              </section>

              <section>
                <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-300">
                  <ListChecks className="size-3.5" /> QA reviews ({reviews.data?.length ?? 0})
                </p>
                <div className="max-h-48 space-y-1.5 overflow-y-auto">
                  {(reviews.data ?? []).length === 0 ? (
                    <p className="rounded-lg border border-dashed border-white/10 p-3 text-[10px] text-slate-500">
                      No reviews recorded.
                    </p>
                  ) : (
                    reviews.data!.map((review) => (
                      <div key={review.id} className="rounded-lg border border-white/8 p-2.5">
                        <div className="flex items-center justify-between">
                          <p className="text-[11px] font-medium capitalize text-slate-200">
                            {review.review_type} · {review.status}
                          </p>
                          {review.score ? <Badge tone="accent">{Number(review.score).toFixed(1)}</Badge> : null}
                        </div>
                        {(review.findings ?? []).slice(0, 3).map((finding, index) => (
                          <p key={index} className="mt-1 text-[10px] text-slate-500">
                            {finding.severity ? `[${finding.severity}] ` : ""}
                            {finding.issue ?? finding.detail ?? "Finding"}
                          </p>
                        ))}
                      </div>
                    ))
                  )}
                </div>
              </section>

              {workspaceId ? <LocalRenderPanel projectId={workspaceId} /> : null}

              {workspaceId ? (
                <ShortsPanel
                  projectId={workspaceId}
                  hasVideo={(assets.data ?? []).some((asset) => asset.asset_type === "video")}
                />
              ) : null}

              <section>
                <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-300">
                  <Wand2 className="size-3.5" /> Assets ({assets.data?.length ?? 0})
                </p>
                <div className="max-h-48 space-y-1.5 overflow-y-auto">
                  {(assets.data ?? []).length === 0 ? (
                    <p className="rounded-lg border border-dashed border-white/10 p-3 text-[10px] text-slate-500">
                      No media assets generated.
                    </p>
                  ) : (
                    assets.data!.map((asset) => (
                      <div key={asset.id} className="flex items-center justify-between rounded-lg border border-white/8 p-2.5">
                        <div>
                          <p className="text-[11px] text-slate-200">{asset.name}</p>
                          <p className="text-[10px] text-slate-500">
                            {asset.asset_type} · {asset.status}
                          </p>
                        </div>
                        <Badge>{asset.mime_type || "file"}</Badge>
                      </div>
                    ))
                  )}
                </div>
              </section>
            </div>
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(calendarId)}
        onClose={() => setCalendarId(null)}
        wide
        title={
          (calendars.data ?? []).find((calendar) => calendar.id === calendarId)?.name ?? "Calendar schedule"
        }
      >
        {calendarItems.isPending ? (
          <p className="text-xs text-slate-500">Loading items…</p>
        ) : (calendarItems.data ?? []).length === 0 ? (
          <EmptyState title="No scheduled items" description="This calendar has no entries." />
        ) : (
          <div className="max-h-[60vh] space-y-2 overflow-y-auto">
            {calendarItems.data!.map((item) => (
              <div key={item.id} className="flex items-center gap-3 rounded-lg border border-white/8 p-3">
                <span className="w-20 shrink-0 text-[10px] text-slate-500">{item.scheduled_date}</span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[11px] font-medium text-slate-200">{item.title}</p>
                  <p className="text-[10px] capitalize text-slate-500">{item.platform}</p>
                </div>
                <StatusBadge status={item.status} />
              </div>
            ))}
          </div>
        )}
      </Modal>

      <Modal
        open={projectOpen}
        onClose={() => setProjectOpen(false)}
        title="New content project"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setProjectOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => createProject.mutate()}
              loading={createProject.isPending}
              disabled={form.title.trim().length < 2}
            >
              Create project
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Title">
            <Input
              value={form.title}
              onChange={(event) => setForm({ ...form, title: event.target.value })}
              placeholder="5 AI workflows that save a small team 10 hours a week"
            />
          </Field>
          <Field label="Brief">
            <Textarea
              value={form.description}
              onChange={(event) => setForm({ ...form, description: event.target.value })}
              placeholder="Core message, angle, references, constraints."
              className="min-h-20"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Content type">
              <Select
                value={form.content_type}
                onChange={(event) => setForm({ ...form, content_type: event.target.value })}
              >
                {contentTypes.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Objective">
              <Input
                value={form.objective}
                onChange={(event) => setForm({ ...form, objective: event.target.value })}
                placeholder="Drive newsletter signups"
              />
            </Field>
          </div>
          <Field label="Target audience">
            <Input
              value={form.target_audience}
              onChange={(event) => setForm({ ...form, target_audience: event.target.value })}
              placeholder="Solo founders using AI"
            />
          </Field>
          <Field label="Platforms">
            <div className="flex flex-wrap gap-2">
              {platformOptions.map((platform) => {
                const checked = form.platforms.includes(platform);
                return (
                  <button
                    key={platform}
                    type="button"
                    onClick={() =>
                      setForm({
                        ...form,
                        platforms: checked
                          ? form.platforms.filter((item) => item !== platform)
                          : [...form.platforms, platform],
                      })
                    }
                    className={`rounded-md border px-2.5 py-1 text-[10px] capitalize transition ${
                      checked
                        ? "border-teal-300/30 bg-teal-300/10 text-teal-200"
                        : "border-white/10 text-slate-400 hover:bg-white/5"
                    }`}
                  >
                    {platform}
                  </button>
                );
              })}
            </div>
          </Field>
        </div>
      </Modal>

      <Modal
        open={ideaOpen}
        onClose={() => setIdeaOpen(false)}
        title="Generate content ideas"
        description="Runs through the content strategist agent. Requires a configured provider."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setIdeaOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => generateIdeas.mutate()}
              loading={generateIdeas.isPending}
              disabled={ideaForm.topic.trim().length < 2}
            >
              <Sparkles className="size-4" /> Generate
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Topic">
            <Input
              value={ideaForm.topic}
              onChange={(event) => setIdeaForm({ ...ideaForm, topic: event.target.value })}
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Platform">
              <Select
                value={ideaForm.platform}
                onChange={(event) => setIdeaForm({ ...ideaForm, platform: event.target.value })}
              >
                {platformOptions.map((platform) => (
                  <option key={platform} value={platform}>
                    {platform}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Count">
              <Input
                type="number"
                min="1"
                max="20"
                value={ideaForm.count}
                onChange={(event) => setIdeaForm({ ...ideaForm, count: Number(event.target.value) })}
              />
            </Field>
          </div>
        </div>
      </Modal>

      <Modal
        open={scriptOpen}
        onClose={() => setScriptOpen(false)}
        title="Generate script"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setScriptOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => generateScript.mutate()} loading={generateScript.isPending}>
              Generate script
            </Button>
          </div>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Language">
            <Input
              value={scriptForm.language}
              onChange={(event) => setScriptForm({ ...scriptForm, language: event.target.value })}
            />
          </Field>
          <Field label="Duration (minutes)">
            <Input
              type="number"
              min="1"
              max="60"
              value={scriptForm.duration_minutes}
              onChange={(event) =>
                setScriptForm({ ...scriptForm, duration_minutes: Number(event.target.value) })
              }
            />
          </Field>
          <Field label="Tone" className="sm:col-span-2">
            <Input
              value={scriptForm.tone}
              onChange={(event) => setScriptForm({ ...scriptForm, tone: event.target.value })}
              placeholder="Direct, practical, no hype"
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={calendarOpen}
        onClose={() => setCalendarOpen(false)}
        title="Generate content calendar"
        description="Creates dated calendar items from the requested cadence and topics."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setCalendarOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => generateCalendar.mutate()} loading={generateCalendar.isPending}>
              Generate
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Month">
              <Input
                type="month"
                value={calendarForm.month}
                onChange={(event) => setCalendarForm({ ...calendarForm, month: event.target.value })}
              />
            </Field>
            <Field label="Platform">
              <Select
                value={calendarForm.platform}
                onChange={(event) => setCalendarForm({ ...calendarForm, platform: event.target.value })}
              >
                {platformOptions.map((platform) => (
                  <option key={platform} value={platform}>
                    {platform}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label="Posts per week">
            <Input
              type="number"
              min="1"
              max="14"
              value={calendarForm.posts_per_week}
              onChange={(event) =>
                setCalendarForm({ ...calendarForm, posts_per_week: Number(event.target.value) })
              }
            />
          </Field>
          <Field label="Topics" hint="One topic per line. Blank uses business context.">
            <Textarea
              value={calendarForm.topics}
              onChange={(event) => setCalendarForm({ ...calendarForm, topics: event.target.value })}
              className="min-h-24"
              placeholder="AI workflow tutorials&#10;Tool comparisons&#10;Case studies"
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={autopilotOpen}
        onClose={() => setAutopilotOpen(false)}
        wide
        title="Run content autopilot"
        description="Generates content end to end. Without auto-publish, qualified posts wait in Approvals."
        footer={
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="flex items-center gap-2 text-[11px] text-slate-400">
              <input
                type="checkbox"
                checked={autopilotForm.auto_publish}
                onChange={(event) =>
                  setAutopilotForm({ ...autopilotForm, auto_publish: event.target.checked })
                }
                className="size-4 accent-teal-300"
              />
              Auto-publish after QA (bypasses approval)
            </label>
            <div className="flex gap-2">
              <Button variant="ghost" onClick={() => setAutopilotOpen(false)}>
                Cancel
              </Button>
              <Button
                onClick={() => runAutopilot.mutate()}
                loading={runAutopilot.isPending}
                disabled={
                  autopilotForm.topic.trim().length < 2 || autopilotForm.platforms.length === 0
                }
              >
                <Sparkles className="size-4" /> Start autopilot
              </Button>
            </div>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Topic" hint="The subject the strategist will turn into a publishable post.">
            <Input
              value={autopilotForm.topic}
              onChange={(event) =>
                setAutopilotForm({ ...autopilotForm, topic: event.target.value })
              }
              placeholder="5 AI workflows that save a small team 10 hours a week"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Objective">
              <Input
                value={autopilotForm.objective}
                onChange={(event) =>
                  setAutopilotForm({ ...autopilotForm, objective: event.target.value })
                }
                placeholder="Drive newsletter signups"
              />
            </Field>
            <Field label="Target audience">
              <Input
                value={autopilotForm.target_audience}
                onChange={(event) =>
                  setAutopilotForm({ ...autopilotForm, target_audience: event.target.value })
                }
                placeholder="Solo founders using AI"
              />
            </Field>
          </div>
          <Field label="Platforms" hint="Connected accounts are selected automatically.">
            <div className="flex flex-wrap gap-2">
              {autopilotPlatforms.map((platform) => {
                const checked = autopilotForm.platforms.includes(platform);
                return (
                  <button
                    key={platform}
                    type="button"
                    onClick={() =>
                      setAutopilotForm({
                        ...autopilotForm,
                        platforms: checked
                          ? autopilotForm.platforms.filter((item) => item !== platform)
                          : [...autopilotForm.platforms, platform],
                      })
                    }
                    className={`rounded-md border px-2.5 py-1 text-[10px] capitalize transition ${
                      checked
                        ? "border-teal-300/30 bg-teal-300/10 text-teal-200"
                        : "border-white/10 text-slate-400 hover:bg-white/5"
                    }`}
                  >
                    {platform}
                  </button>
                );
              })}
            </div>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Field label="Content type">
              <Select
                value={autopilotForm.content_type}
                onChange={(event) =>
                  setAutopilotForm({ ...autopilotForm, content_type: event.target.value })
                }
              >
                {contentTypes.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Duration (min)">
              <Input
                type="number"
                min="1"
                max="60"
                value={autopilotForm.duration_minutes}
                onChange={(event) =>
                  setAutopilotForm({
                    ...autopilotForm,
                    duration_minutes: Number(event.target.value),
                  })
                }
              />
            </Field>
            <Field label="Aspect ratio">
              <Select
                value={autopilotForm.aspect_ratio}
                onChange={(event) =>
                  setAutopilotForm({ ...autopilotForm, aspect_ratio: event.target.value })
                }
              >
                <option value="9:16">9:16 vertical</option>
                <option value="16:9">16:9 landscape</option>
                <option value="1:1">1:1 square</option>
              </Select>
            </Field>
            <Field label="Schedule at" hint="Blank publishes or requests approval immediately.">
              <Input
                type="datetime-local"
                value={autopilotForm.scheduled_at}
                onChange={(event) =>
                  setAutopilotForm({ ...autopilotForm, scheduled_at: event.target.value })
                }
              />
            </Field>
          </div>
          <Field label="Thumbnail prompt" hint="Optional. Leave blank to use the project brief.">
            <Textarea
              value={autopilotForm.media_prompt}
              onChange={(event) =>
                setAutopilotForm({ ...autopilotForm, media_prompt: event.target.value })
              }
              className="min-h-16"
              placeholder="Bold, truthful visual with clear focal subject and room for a short title."
            />
          </Field>
          <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            {(
              [
                ["generate_seo", "SEO metadata"],
                ["generate_thumbnail", "Thumbnail"],
                ["generate_voiceover", "Voice-over"],
                ["render_video", "Render video"],
              ] as const
            ).map(([key, label]) => (
              <label
                key={key}
                className="flex items-center gap-2 rounded-lg border border-white/8 bg-black/20 px-3 py-2 text-[11px] text-slate-300"
              >
                <input
                  type="checkbox"
                  checked={autopilotForm[key]}
                  onChange={(event) =>
                    setAutopilotForm({ ...autopilotForm, [key]: event.target.checked })
                  }
                  className="size-4 accent-teal-300"
                />
                {label}
              </label>
            ))}
          </div>
          <p className="rounded-lg border border-white/8 bg-white/[0.02] p-3 text-[10px] leading-relaxed text-slate-500">
            Requires an AI provider, configured budget, and FFmpeg for video. Optional media steps that
            are unavailable are skipped with notices. TikTok public posting still depends on TikTok API
            approval; Instagram and Pinterest require a public APP_BASE_URL for media.
          </p>
        </div>
      </Modal>
    </div>
  );
}
