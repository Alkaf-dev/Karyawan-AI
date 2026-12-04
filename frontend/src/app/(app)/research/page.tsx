"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpenCheck,
  ExternalLink,
  FileSearch,
  FlaskConical,
  Lightbulb,
  Play,
  Plus,
  Quote,
  ShieldQuestion,
  Sparkles,
} from "lucide-react";
import { useMemo, useState } from "react";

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
  StatCard,
  StatusBadge,
  Tabs,
  Textarea,
} from "@/components/ui";
import { get, post } from "@/lib/api";
import type { ResearchProject, ResearchReport } from "@/lib/types";
import { apiErrorMessage, timeAgo } from "@/lib/utils";

type RunResult = {
  project: ResearchProject;
  task_status: string;
  task_error: string;
  report: ResearchReport | null;
};

type TabKey = "projects" | "reports";

const researchTypes = [
  ["market", "Market research"],
  ["competitor", "Competitor analysis"],
  ["audience", "Audience research"],
  ["keyword", "Keyword research"],
  ["affiliate", "Affiliate opportunities"],
  ["trend", "Trend scan"],
];

const examplePrompt =
  "Explain the practices small teams use to build recurring revenue with AI-assisted content. Prioritize verifiable sources and flag anything uncertain.";

export default function ResearchPage() {
  const { businessId, business } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<TabKey>("projects");
  const [createOpen, setCreateOpen] = useState(false);
  const [activeReport, setActiveReport] = useState<ResearchReport | null>(null);
  const [form, setForm] = useState({
    title: "",
    objective: "",
    research_type: "market",
    run_now: true,
  });

  const projects = useQuery({
    queryKey: ["research-projects", businessId],
    queryFn: () => get<ResearchProject[]>(`/businesses/${businessId}/research/projects`),
    enabled: Boolean(businessId),
  });
  const reports = useQuery({
    queryKey: ["research-reports", businessId],
    queryFn: () => get<ResearchReport[]>(`/businesses/${businessId}/research/reports`),
    enabled: Boolean(businessId),
  });

  const reportByProject = useMemo(() => {
    const map = new Map<string, ResearchReport>();
    for (const report of reports.data ?? []) {
      if (!map.has(report.project_id)) map.set(report.project_id, report);
    }
    return map;
  }, [reports.data]);

  const createProject = useMutation({
    mutationFn: () =>
      post<RunResult>(`/businesses/${businessId}/research/projects`, form),
    onSuccess: async (result) => {
      const ok = result.report !== null;
      toast({
        title: ok ? "Research report ready" : "Research project created",
        description: ok
          ? "Open the report to review findings and sources."
          : result.task_error || "The report will appear when the research task succeeds.",
        tone: ok ? "success" : "info",
      });
      setCreateOpen(false);
      setForm({ title: "", objective: "", research_type: "market", run_now: true });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["research-projects", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["research-reports", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["tasks", businessId] }),
      ]);
      if (result.report) setActiveReport(result.report);
    },
    onError: (error) =>
      toast({ title: "Research failed to start", description: apiErrorMessage(error), tone: "error" }),
  });

  const rerun = useMutation({
    mutationFn: (id: string) => post<RunResult>(`/research/projects/${id}/run`),
    onSuccess: async (result) => {
      toast({
        title: result.report ? "Report refreshed" : "Run finished without a report",
        description: result.report
          ? undefined
          : result.task_error || "Check provider configuration and budget.",
        tone: result.report ? "success" : "info",
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["research-projects", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["research-reports", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["tasks", businessId] }),
      ]);
      if (result.report) setActiveReport(result.report);
    },
    onError: (error) =>
      toast({ title: "Run failed", description: apiErrorMessage(error), tone: "error" }),
  });

  if (!businessId) {
    return (
      <Card>
        <EmptyState
          icon={<FileSearch className="size-5" />}
          title="Select a business first"
          description="Research is grounded in the selected business context."
        />
      </Card>
    );
  }

  const verifiedSources = (reports.data ?? []).reduce((sum, report) => sum + report.sources.length, 0);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence"
        title="Research"
        description={`${business?.name ?? "This business"} builds grounded research from configured AI providers. No providers means no reports — results are never fabricated.`}
        actions={
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="size-4" /> New research
          </Button>
        }
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="Projects" value={projects.data?.length ?? "—"} icon={<FlaskConical className="size-4" />} />
        <StatCard label="Reports" value={reports.data?.length ?? "—"} icon={<BookOpenCheck className="size-4" />} tone="accent" />
        <StatCard label="Cited sources" value={verifiedSources} icon={<Quote className="size-4" />} />
      </div>

      <Tabs
        tabs={[
          { value: "projects", label: "Projects", count: projects.data?.length },
          { value: "reports", label: "Reports", count: reports.data?.length },
        ]}
        value={tab}
        onChange={(value) => setTab(value as TabKey)}
      />

      {tab === "projects" ? (
        projects.isPending ? (
          <LoadingCard label="Loading research" />
        ) : (projects.data ?? []).length === 0 ? (
          <Card>
            <EmptyState
              icon={<FileSearch className="size-5" />}
              title="No research projects"
              description="Start with a clear objective. Reports include assumptions and confidence levels."
              action={
                <Button onClick={() => setCreateOpen(true)}>
                  <Plus className="size-4" /> New research
                </Button>
              }
            />
          </Card>
        ) : (
          <div className="grid gap-3 xl:grid-cols-2">
            {(projects.data ?? []).map((project) => {
              const report = reportByProject.get(project.id);
              return (
                <Card key={project.id} className="panel-hover p-5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold text-white">{project.title}</h3>
                        <StatusBadge status={project.status} />
                      </div>
                      <p className="mt-1 text-[10px] uppercase tracking-[0.14em] text-slate-500">
                        {project.research_type} · {timeAgo(project.created_at)}
                      </p>
                    </div>
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={rerun.isPending && rerun.variables === project.id}
                      onClick={() => rerun.mutate(project.id)}
                    >
                      <Play className="size-3" /> Run
                    </Button>
                  </div>
                  <p className="mt-3 line-clamp-3 text-[11px] leading-relaxed text-slate-400">
                    {project.objective}
                  </p>
                  <div className="mt-4 flex items-center justify-between border-t border-white/8 pt-3">
                    {report ? (
                      <button
                        type="button"
                        onClick={() => setActiveReport(report)}
                        className="flex items-center gap-1 text-[11px] text-teal-300"
                      >
                        Open report <ExternalLink className="size-3" />
                      </button>
                    ) : (
                      <span className="text-[10px] text-slate-600">No report generated yet</span>
                    )}
                    {report ? <Badge tone="accent">{report.confidence} confidence</Badge> : null}
                  </div>
                </Card>
              );
            })}
          </div>
        )
      ) : (reports.data ?? []).length === 0 ? (
        <Card>
          <EmptyState
            icon={<BookOpenCheck className="size-5" />}
            title="No reports"
            description="Reports appear only after a research task succeeds with a configured provider."
          />
        </Card>
      ) : (
        <div className="grid gap-3 xl:grid-cols-2">
          {(reports.data ?? []).map((report) => (
            <button
              key={report.id}
              type="button"
              onClick={() => setActiveReport(report)}
              className="panel panel-hover rounded-2xl p-5 text-left"
            >
              <div className="flex items-start justify-between gap-3">
                <h3 className="text-sm font-semibold text-white">{report.title}</h3>
                <Badge tone={report.confidence === "high" ? "success" : report.confidence === "medium" ? "warning" : "neutral"}>
                  {report.confidence}
                </Badge>
              </div>
              <p className="mt-2 line-clamp-3 text-[11px] leading-relaxed text-slate-400">
                {report.executive_summary}
              </p>
              <div className="mt-3 flex items-center gap-3 text-[10px] text-slate-500">
                <span>{report.findings.length} findings</span>
                <span>{report.sources.length} sources</span>
                <span>{report.verified_facts_count} verified</span>
                <span className="ml-auto">{timeAgo(report.created_at)}</span>
              </div>
            </button>
          ))}
        </div>
      )}

      <Modal
        open={Boolean(activeReport)}
        onClose={() => setActiveReport(null)}
        wide
        title={activeReport?.title ?? "Research report"}
        description={activeReport ? `${activeReport.confidence} confidence · ${activeReport.verified_facts_count} verified facts` : undefined}
      >
        {activeReport ? (
          <div className="space-y-5">
            <section>
              <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-teal-300/80">
                Executive summary
              </p>
              <p className="whitespace-pre-wrap text-[11px] leading-relaxed text-slate-300">
                {activeReport.executive_summary}
              </p>
            </section>

            {activeReport.methodology ? (
              <section>
                <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">
                  Methodology
                </p>
                <p className="text-[11px] leading-relaxed text-slate-400">{activeReport.methodology}</p>
              </section>
            ) : null}

            <section>
              <p className="mb-2 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">
                <Lightbulb className="size-3" /> Findings
              </p>
              <div className="space-y-2">
                {activeReport.findings.map((finding, index) => (
                  <div key={index} className="rounded-lg border border-white/8 bg-white/[0.02] p-3">
                    <p className="text-[11px] font-medium text-slate-200">
                      {finding.title ?? `Finding ${index + 1}`}
                    </p>
                    {finding.detail ? (
                      <p className="mt-1 text-[11px] leading-relaxed text-slate-400">{finding.detail}</p>
                    ) : null}
                    {finding.evidence ? (
                      <p className="mt-1 border-l border-teal-300/30 pl-2 text-[10px] italic text-slate-500">
                        {finding.evidence}
                      </p>
                    ) : null}
                  </div>
                ))}
                {activeReport.findings.length === 0 ? (
                  <p className="text-[11px] text-slate-500">No structured findings.</p>
                ) : null}
              </div>
            </section>

            <section className="grid gap-4 sm:grid-cols-2">
              <div>
                <p className="mb-2 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">
                  <ShieldQuestion className="size-3" /> Assumptions
                </p>
                {activeReport.assumptions.length ? (
                  <ul className="list-inside list-disc space-y-1 text-[10px] leading-relaxed text-slate-400">
                    {activeReport.assumptions.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-[10px] text-slate-500">None recorded.</p>
                )}
              </div>
              <div>
                <p className="mb-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">
                  Sources
                </p>
                {activeReport.sources.length ? (
                  <ul className="space-y-1">
                    {activeReport.sources.map((source, index) => (
                      <li key={index} className="truncate text-[10px]">
                        {source.url ? (
                          <a
                            href={source.url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-teal-300 hover:underline"
                          >
                            {source.title || source.url}
                          </a>
                        ) : (
                          <span className="text-slate-400">{source.title ?? "Untitled source"}</span>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-[10px] text-slate-500">No sources cited.</p>
                )}
              </div>
            </section>
          </div>
        ) : null}
      </Modal>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New research project"
        description="Research runs through an agent with configured provider access. Reports preserve assumptions and confidence."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => createProject.mutate()}
              loading={createProject.isPending}
              disabled={form.title.trim().length < 3 || form.objective.trim().length < 5}
            >
              <Sparkles className="size-4" /> Create {form.run_now ? "& run" : "project"}
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Title">
            <Input
              value={form.title}
              onChange={(event) => setForm({ ...form, title: event.target.value })}
              placeholder="Recurring revenue opportunities for small AI teams"
            />
          </Field>
          <Field
            label="Objective"
            hint="Specific questions produce far better reports than vague topics."
          >
            <Textarea
              value={form.objective}
              onChange={(event) => setForm({ ...form, objective: event.target.value })}
              placeholder={examplePrompt}
              className="min-h-28"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Research type">
              <select
                value={form.research_type}
                onChange={(event) => setForm({ ...form, research_type: event.target.value })}
                className="h-10 w-full rounded-lg border border-white/10 bg-black/25 px-3 text-sm text-white"
              >
                {researchTypes.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </Field>
            <label className="flex cursor-pointer items-center gap-2 self-end pb-2 text-[11px] text-slate-400">
              <input
                type="checkbox"
                checked={form.run_now}
                onChange={(event) => setForm({ ...form, run_now: event.target.checked })}
                className="size-3.5 accent-teal-300"
              />
              Run immediately after creating
            </label>
          </div>
        </div>
      </Modal>
    </div>
  );
}
