"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlarmClock,
  Ban,
  Bot,
  CalendarClock,
  CheckSquare,
  ChevronRight,
  Clock,
  ListChecks,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Trash2,
  Workflow as WorkflowIcon,
} from "lucide-react";
import { useMemo, useState } from "react";

import { useBusiness, useToast } from "@/components/providers";
import {
  Badge,
  Button,
  Card,
  CardHeader,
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
import { del, get, patch, post } from "@/lib/api";
import type { Agent, ScheduledJob, Task, Workflow } from "@/lib/types";
import { apiErrorMessage, formatDate, timeAgo } from "@/lib/utils";

type TabKey = "tasks" | "workflows" | "scheduler";

const taskTypes = [
  "general",
  "content_generation",
  "content_script",
  "social_publish",
  "research",
  "seo",
  "analytics_review",
  "youtube_publish",
  "compliance",
  "technical_qa",
  "sales_outreach",
  "operations",
  "financial_report",
  "executive_report",
];

export default function TasksPage() {
  const { businessId, business } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<TabKey>("tasks");
  const [status, setStatus] = useState("all");
  const [search, setSearch] = useState("");
  const [detailId, setDetailId] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [createWorkflowOpen, setCreateWorkflowOpen] = useState(false);
  const [jobOpen, setJobOpen] = useState(false);
  const [form, setForm] = useState({
    title: "",
    description: "",
    task_type: "general",
    priority: "normal",
    assigned_agent_id: "",
  });
  const [workflowKey, setWorkflowKey] = useState("research_to_strategy");
  const [jobForm, setJobForm] = useState({
    name: "",
    job_type: "daily_operations",
    cron: "0 9 * * *",
    workflow_id: "",
  });

  const tasks = useQuery({
    queryKey: ["tasks", businessId, status],
    queryFn: () =>
      get<Task[]>(
        `/businesses/${businessId}/tasks${status !== "all" ? `?status_filter=${status}` : ""}`,
      ),
    enabled: Boolean(businessId),
  });
  const agents = useQuery({
    queryKey: ["agents", businessId],
    queryFn: () => get<Agent[]>(`/agents?business_id=${businessId}`),
    enabled: Boolean(businessId),
  });
  const workflows = useQuery({
    queryKey: ["workflows", businessId],
    queryFn: () => get<Workflow[]>(`/businesses/${businessId}/workflows`),
    enabled: Boolean(businessId),
  });
  const jobs = useQuery({
    queryKey: ["scheduled-jobs", businessId],
    queryFn: () => get<ScheduledJob[]>(`/businesses/${businessId}/scheduled-jobs`),
    enabled: Boolean(businessId),
  });
  const detail = useQuery({
    queryKey: ["task", detailId],
    queryFn: () => get<Task>(`/tasks/${detailId}`),
    enabled: Boolean(detailId),
  });

  const agentName = useMemo(() => {
    const map = new Map((agents.data ?? []).map((agent) => [agent.id, agent.name]));
    return (id: string | null) => (id ? map.get(id) ?? "Unassigned" : "Unassigned");
  }, [agents.data]);

  const filteredTasks = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (tasks.data ?? []).filter(
      (task) => !term || task.title.toLowerCase().includes(term) || task.task_type.includes(term),
    );
  }, [tasks.data, search]);

  const counts = useMemo(() => {
    const rows = tasks.data ?? [];
    return {
      pending: rows.filter((task) => task.status === "pending").length,
      running: rows.filter((task) => task.status === "running").length,
      completed: rows.filter((task) => task.status === "completed").length,
      failed: rows.filter((task) => ["failed", "blocked"].includes(task.status)).length,
    };
  }, [tasks.data]);

  const action = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "execute" | "retry" | "cancel" }) =>
      action === "execute"
        ? post<{ status: string }>(`/tasks/${id}/execute`)
        : action === "retry"
          ? post<{ status: string }>(`/tasks/${id}/retry`)
          : post<Task>(`/tasks/${id}/cancel`),
    onSuccess: async (result) => {
      toast({
        title: "Task updated",
        description: `Status: ${(result as { status?: string }).status ?? "updated"}`,
        tone: "success",
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["tasks", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["task", detailId] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["approvals"] }),
      ]);
    },
    onError: (error) =>
      toast({ title: "Action failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const createTask = useMutation({
    mutationFn: () =>
      post<Task>(`/businesses/${businessId}/tasks`, {
        title: form.title,
        description: form.description,
        task_type: form.task_type,
        priority: form.priority,
        assigned_agent_id: form.assigned_agent_id || null,
        input: {},
      }),
    onSuccess: async () => {
      toast({ title: "Task created", tone: "success" });
      setCreateOpen(false);
      setForm({ title: "", description: "", task_type: "general", priority: "normal", assigned_agent_id: "" });
      await queryClient.invalidateQueries({ queryKey: ["tasks", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not create task", description: apiErrorMessage(error), tone: "error" }),
  });

  const runWorkflow = useMutation({
    mutationFn: (id: string) => post<{ status: string }>(`/workflows/${id}/run`, { input: {} }),
    onSuccess: async (run) => {
      toast({
        title: `Workflow ${run.status}`,
        description: "Open tasks to follow execution and approvals.",
        tone: run.status === "completed" ? "success" : "info",
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["tasks", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["approvals"] }),
      ]);
    },
    onError: (error) =>
      toast({ title: "Workflow failed to start", description: apiErrorMessage(error), tone: "error" }),
  });

  const addWorkflow = useMutation({
    mutationFn: () =>
      post<Workflow>(`/businesses/${businessId}/workflows/from-template?template_key=${workflowKey}`, {}),
    onSuccess: async () => {
      toast({ title: "Workflow created", tone: "success" });
      setCreateWorkflowOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["workflows", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not create workflow", description: apiErrorMessage(error), tone: "error" }),
  });

  const createJob = useMutation({
    mutationFn: () =>
      post<ScheduledJob>(`/businesses/${businessId}/scheduled-jobs`, {
        business_id: businessId,
        name: jobForm.name,
        job_type: jobForm.job_type,
        cron: jobForm.cron,
        payload: jobForm.job_type === "workflow" ? { workflow_id: jobForm.workflow_id } : {},
        enabled: true,
      }),
    onSuccess: async () => {
      toast({ title: "Schedule created", tone: "success" });
      setJobOpen(false);
      setJobForm({ name: "", job_type: "daily_operations", cron: "0 9 * * *", workflow_id: "" });
      await queryClient.invalidateQueries({ queryKey: ["scheduled-jobs", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not create schedule", description: apiErrorMessage(error), tone: "error" }),
  });

  const toggleJob = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      patch<ScheduledJob>(`/scheduled-jobs/${id}`, { enabled }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["scheduled-jobs", businessId] });
    },
    onError: (error) =>
      toast({ title: "Update failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const deleteJob = useMutation({
    mutationFn: (id: string) => del<{ message: string }>(`/scheduled-jobs/${id}`),
    onSuccess: async () => {
      toast({ title: "Schedule removed", tone: "success" });
      await queryClient.invalidateQueries({ queryKey: ["scheduled-jobs", businessId] });
    },
  });

  if (!businessId) {
    return (
      <Card>
        <EmptyState
          icon={<CheckSquare className="size-5" />}
          title="Select a business first"
          description="Tasks and workflows are scoped to a business."
        />
      </Card>
    );
  }

  const selectedTask = detail.data ?? (tasks.data ?? []).find((task) => task.id === detailId);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Execution layer"
        title="Tasks & workflows"
        description={`${business?.name ?? "This business"} executes work through deterministic tools, AI agents, and approval-gated workflows.`}
        actions={
          <>
            <Button variant="secondary" onClick={() => setCreateOpen(true)}>
              <Plus className="size-4" /> New task
            </Button>
            <Button onClick={() => setCreateWorkflowOpen(true)}>
              <WorkflowIcon className="size-4" /> New workflow
            </Button>
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Pending" value={counts.pending} icon={<Clock className="size-4" />} />
        <StatCard label="Running" value={counts.running} icon={<Loader2 className="size-4" />} tone="accent" />
        <StatCard label="Completed" value={counts.completed} icon={<ListChecks className="size-4" />} tone="accent" />
        <StatCard label="Failed / blocked" value={counts.failed} icon={<Ban className="size-4" />} tone="danger" />
      </div>

      <Tabs
        tabs={[
          { value: "tasks", label: "Tasks", count: tasks.data?.length },
          { value: "workflows", label: "Workflows", count: workflows.data?.length },
          { value: "scheduler", label: "Scheduler", count: jobs.data?.length },
        ]}
        value={tab}
        onChange={(value) => setTab(value as TabKey)}
      />

      {tab === "tasks" ? (
        <Card>
          <div className="flex flex-wrap items-center gap-2 border-b border-white/8 p-4">
            <div className="relative min-w-48 flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-slate-500" />
              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search tasks"
                className="h-9 pl-9 text-xs"
              />
            </div>
            <Select
              value={status}
              onChange={(event) => setStatus(event.target.value)}
              className="h-9 w-40 text-xs"
            >
              {["all", "pending", "running", "awaiting_approval", "completed", "failed", "blocked", "cancelled"].map(
                (item) => (
                  <option key={item} value={item}>
                    {item === "all" ? "All statuses" : item.replace(/_/g, " ")}
                  </option>
                ),
              )}
            </Select>
            <Button
              variant="ghost"
              size="icon"
              onClick={() => tasks.refetch()}
              aria-label="Refresh tasks"
            >
              <RefreshCw className="size-4" />
            </Button>
          </div>

          {tasks.isPending ? (
            <LoadingCard label="Loading tasks" />
          ) : filteredTasks.length === 0 ? (
            <EmptyState
              icon={<CheckSquare className="size-5" />}
              title="No tasks here"
              description="Create a task or run a workflow to start execution."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-left text-xs">
                <thead>
                  <tr className="border-b border-white/8 text-[10px] uppercase tracking-[0.12em] text-slate-500">
                    <th className="px-5 py-2.5 font-medium">Task</th>
                    <th className="px-3 py-2.5 font-medium">Agent</th>
                    <th className="px-3 py-2.5 font-medium">Type</th>
                    <th className="px-3 py-2.5 font-medium">Status</th>
                    <th className="px-3 py-2.5 font-medium">Created</th>
                    <th className="px-3 py-2.5 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredTasks.map((task) => (
                    <tr
                      key={task.id}
                      onClick={() => setDetailId(task.id)}
                      className="cursor-pointer border-b border-white/5 transition hover:bg-white/[0.025]"
                    >
                      <td className="max-w-[260px] px-5 py-3">
                        <p className="truncate font-medium text-white">{task.title}</p>
                        <p className="truncate text-[10px] text-slate-500">
                          {task.output?.summary || task.description || "No summary yet"}
                        </p>
                      </td>
                      <td className="px-3 py-3 text-slate-400">{agentName(task.assigned_agent_id)}</td>
                      <td className="px-3 py-3 text-slate-400">{task.task_type.replace(/_/g, " ")}</td>
                      <td className="px-3 py-3">
                        <StatusBadge status={task.status} />
                      </td>
                      <td className="px-3 py-3 text-slate-500">{timeAgo(task.created_at)}</td>
                      <td className="px-3 py-3 text-right">
                        <ChevronRight className="ml-auto size-4 text-slate-500" />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ) : null}

      {tab === "workflows" ? (
        <div className="space-y-3">
          {(workflows.data ?? []).length === 0 ? (
            <Card>
              <EmptyState
                icon={<WorkflowIcon className="size-5" />}
                title="No workflows"
                description="Start from a template to orchestrate multi-step work."
                action={
                  <Button onClick={() => setCreateWorkflowOpen(true)}>
                    <Plus className="size-4" /> Add workflow
                  </Button>
                }
              />
            </Card>
          ) : (
            (workflows.data ?? []).map((workflow) => (
              <Card key={workflow.id} className="panel-hover p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-white">{workflow.name}</h3>
                      <StatusBadge status={workflow.status} />
                      <Badge>{workflow.workflow_type.replace(/_/g, " ")}</Badge>
                      {workflow.schedule_cron ? (
                        <Badge tone="info">
                          <AlarmClock className="size-3" /> {workflow.schedule_cron}
                        </Badge>
                      ) : null}
                    </div>
                    <p className="mt-1 max-w-2xl text-[11px] leading-relaxed text-slate-400">
                      {workflow.description}
                    </p>
                  </div>
                  <Button
                    size="sm"
                    loading={runWorkflow.isPending && runWorkflow.variables === workflow.id}
                    onClick={() => runWorkflow.mutate(workflow.id)}
                  >
                    <Play className="size-3.5" /> Run workflow
                  </Button>
                </div>
                <div className="mt-4 flex flex-wrap items-center gap-1.5">
                  {(workflow.definition?.steps ?? []).map((step, index) => (
                    <span key={`${workflow.id}-${step.name}`} className="flex items-center gap-1.5">
                      {index > 0 ? <ChevronRight className="size-3 text-slate-600" /> : null}
                      <span className="rounded-md border border-white/8 bg-white/[0.03] px-2 py-1 text-[10px] text-slate-300">
                        {step.name.replace(/_/g, " ")}
                      </span>
                    </span>
                  ))}
                </div>
              </Card>
            ))
          )}
        </div>
      ) : null}

      {tab === "scheduler" ? (
        <Card>
          <CardHeader
            title="Scheduled automation"
            description="Cron jobs run through the autonomy engine. Disabled jobs pause without deleting history."
            action={
              <Button size="sm" variant="secondary" onClick={() => setJobOpen(true)}>
                <Plus className="size-3.5" /> Add schedule
              </Button>
            }
          />
          <div className="p-5 pt-3">
            {(jobs.data ?? []).length === 0 ? (
              <EmptyState
                icon={<CalendarClock className="size-5" />}
                title="No schedules"
                description="Automate daily operations, executive reports, or recurring workflows."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[680px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-white/8 text-[10px] uppercase tracking-[0.12em] text-slate-500">
                      <th className="py-2.5 font-medium">Job</th>
                      <th className="py-2.5 font-medium">Cron</th>
                      <th className="py-2.5 font-medium">Next run</th>
                      <th className="py-2.5 font-medium">Enabled</th>
                      <th className="py-2.5 text-right font-medium">Remove</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(jobs.data ?? []).map((job) => (
                      <tr key={job.id} className="border-b border-white/5">
                        <td className="py-3">
                          <p className="font-medium text-white">{job.name}</p>
                          <p className="text-[10px] text-slate-500">{job.job_type.replace(/_/g, " ")}</p>
                        </td>
                        <td className="py-3 font-mono text-[11px] text-slate-400">{job.cron}</td>
                        <td className="py-3 text-slate-500">
                          {job.next_run_at ? formatDate(job.next_run_at) : "—"}
                        </td>
                        <td className="py-3">
                          <button
                            type="button"
                            disabled={toggleJob.isPending}
                            onClick={() => toggleJob.mutate({ id: job.id, enabled: !job.enabled })}
                            className={`relative h-5 w-9 rounded-full transition ${
                              job.enabled ? "bg-teal-300" : "bg-white/10"
                            }`}
                            aria-label={job.enabled ? "Disable schedule" : "Enable schedule"}
                          >
                            <span
                              className={`absolute top-0.5 size-4 rounded-full bg-slate-950 transition ${
                                job.enabled ? "left-4.5" : "left-0.5"
                              }`}
                            />
                          </button>
                        </td>
                        <td className="py-3 text-right">
                          <Button
                            variant="ghost"
                            size="icon"
                            onClick={() => deleteJob.mutate(job.id)}
                            aria-label="Delete schedule"
                          >
                            <Trash2 className="size-3.5 text-rose-300" />
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </Card>
      ) : null}

      <Modal
        open={Boolean(detailId)}
        onClose={() => setDetailId(null)}
        wide
        title={selectedTask?.title ?? "Task detail"}
        description={selectedTask ? `${selectedTask.task_type.replace(/_/g, " ")} · ${timeAgo(selectedTask.created_at)}` : undefined}
      >
        {detail.isPending && !selectedTask ? (
          <p className="py-8 text-center text-xs text-slate-500">Loading detail…</p>
        ) : selectedTask ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={selectedTask.status} />
              <Badge>{selectedTask.priority}</Badge>
              <Badge>{agentName(selectedTask.assigned_agent_id)}</Badge>
              {selectedTask.quality_score ? (
                <Badge tone="accent">QA {Number(selectedTask.quality_score).toFixed(1)}</Badge>
              ) : null}
              {selectedTask.retry_count > 0 ? (
                <Badge tone="warning">
                  Retry {selectedTask.retry_count}/{selectedTask.max_retries}
                </Badge>
              ) : null}
            </div>

            {selectedTask.description ? (
              <p className="rounded-lg border border-white/8 bg-black/20 p-3 text-[11px] leading-relaxed text-slate-400">
                {selectedTask.description}
              </p>
            ) : null}

            {selectedTask.error ? (
              <p className="rounded-lg border border-rose-400/20 bg-rose-400/5 p-3 text-[11px] leading-relaxed text-rose-200">
                {selectedTask.error}
              </p>
            ) : null}

            {selectedTask.output?.summary || selectedTask.output?.deliverable ? (
              <div>
                <p className="mb-2 text-xs font-medium text-slate-300">Latest output</p>
                <div className="space-y-2 rounded-lg border border-white/8 p-3">
                  {selectedTask.output.summary ? (
                    <p className="text-[11px] leading-relaxed text-slate-300">
                      {selectedTask.output.summary}
                    </p>
                  ) : null}
                  {selectedTask.output.deliverable ? (
                    <p className="whitespace-pre-wrap border-t border-white/8 pt-2 text-[11px] leading-relaxed text-slate-400">
                      {selectedTask.output.deliverable}
                    </p>
                  ) : null}
                  {(selectedTask.output.recommendations ?? []).length > 0 ? (
                    <ul className="list-inside list-disc space-y-1 border-t border-white/8 pt-2 text-[11px] text-slate-400">
                      {selectedTask.output.recommendations!.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              </div>
            ) : null}

            <div>
              <p className="mb-2 flex items-center gap-2 text-xs font-medium text-slate-300">
                <Bot className="size-3.5" /> Execution log
              </p>
              {(detail.data?.logs ?? []).length === 0 ? (
                <p className="text-[11px] text-slate-500">No logs yet.</p>
              ) : (
                <div className="max-h-56 space-y-1.5 overflow-y-auto rounded-lg border border-white/8 p-3">
                  {(detail.data?.logs ?? []).map((log) => (
                    <div key={log.id} className="flex items-start gap-2 text-[10px]">
                      <span className="mt-0.5 shrink-0 uppercase text-slate-600">{log.level}</span>
                      <span className="flex-1 text-slate-400">{log.message}</span>
                      <span className="shrink-0 text-slate-600">{timeAgo(log.created_at)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/8 pt-4">
              <div className="flex flex-wrap gap-2">
                {["pending", "failed", "blocked", "awaiting_approval"].includes(selectedTask.status) ? (
                  <Button
                    size="sm"
                    loading={action.isPending}
                    onClick={() =>
                      action.mutate({
                        id: selectedTask.id,
                        action: selectedTask.status === "pending" ? "execute" : "retry",
                      })
                    }
                  >
                    {selectedTask.status === "pending" ? (
                      <Play className="size-3.5" />
                    ) : (
                      <RotateCcw className="size-3.5" />
                    )}
                    {selectedTask.status === "pending" ? "Execute now" : "Retry"}
                  </Button>
                ) : null}
                {!["completed", "cancelled"].includes(selectedTask.status) ? (
                  <Button
                    variant="danger"
                    size="sm"
                    loading={action.isPending}
                    onClick={() => action.mutate({ id: selectedTask.id, action: "cancel" })}
                  >
                    <Ban className="size-3.5" /> Cancel
                  </Button>
                ) : null}
              </div>
              <div className="flex items-center gap-3 text-[10px] text-slate-500">
                {selectedTask.workflow_run_id ? (
                  <span className="flex items-center gap-1">
                    <WorkflowIcon className="size-3" /> workflow run
                  </span>
                ) : null}
                <span>{formatDate(selectedTask.created_at)}</span>
              </div>
            </div>
          </div>
        ) : (
          <p className="text-xs text-slate-500">Task unavailable.</p>
        )}
      </Modal>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create a task"
        description="Tasks run through the agent runtime. Deterministic types work without AI keys."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => createTask.mutate()}
              loading={createTask.isPending}
              disabled={form.title.trim().length < 2}
            >
              Create task
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Title">
            <Input
              value={form.title}
              onChange={(event) => setForm({ ...form, title: event.target.value })}
              placeholder="Draft the Q3 executive summary"
            />
          </Field>
          <Field label="Brief">
            <Textarea
              value={form.description}
              onChange={(event) => setForm({ ...form, description: event.target.value })}
              placeholder="What outcome is required, constraints, and relevant context."
              className="min-h-20"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Task type">
              <Select
                value={form.task_type}
                onChange={(event) => setForm({ ...form, task_type: event.target.value })}
              >
                {taskTypes.map((item) => (
                  <option key={item} value={item}>
                    {item.replace(/_/g, " ")}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Priority">
              <Select
                value={form.priority}
                onChange={(event) => setForm({ ...form, priority: event.target.value })}
              >
                {["low", "normal", "high", "urgent"].map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label="Assign to" hint="Leave blank to auto-route by task type.">
            <Select
              value={form.assigned_agent_id}
              onChange={(event) => setForm({ ...form, assigned_agent_id: event.target.value })}
            >
              <option value="">Auto-assign</option>
              {(agents.data ?? []).map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.name} · {agent.role_title}
                </option>
              ))}
            </Select>
          </Field>
        </div>
      </Modal>

      <Modal
        open={createWorkflowOpen}
        onClose={() => setCreateWorkflowOpen(false)}
        title="Create workflow from template"
        description="Templates create ordered steps connected to the right specialists."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setCreateWorkflowOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => addWorkflow.mutate()} loading={addWorkflow.isPending}>
              Add workflow
            </Button>
          </div>
        }
      >
        <Field label="Template">
          <Select value={workflowKey} onChange={(event) => setWorkflowKey(event.target.value)}>
            <option value="research_to_strategy">Research → strategy</option>
            <option value="youtube_video_pipeline">YouTube video pipeline</option>
            <option value="weekly_executive_report">Weekly executive report</option>
            <option value="content_calendar">Content calendar</option>
          </Select>
        </Field>
      </Modal>

      <Modal
        open={jobOpen}
        onClose={() => setJobOpen(false)}
        title="Add a scheduled job"
        description="Cron expressions are evaluated in UTC by the autonomy engine."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setJobOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => createJob.mutate()}
              loading={createJob.isPending}
              disabled={jobForm.name.trim().length < 2}
            >
              Save schedule
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Name">
            <Input
              value={jobForm.name}
              onChange={(event) => setJobForm({ ...jobForm, name: event.target.value })}
              placeholder="Daily operating brief"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Job type">
              <Select
                value={jobForm.job_type}
                onChange={(event) => setJobForm({ ...jobForm, job_type: event.target.value })}
              >
                <option value="daily_operations">Daily operations</option>
                <option value="weekly_report">Weekly report</option>
                <option value="executive_report">Executive report</option>
                <option value="workflow">Run workflow</option>
              </Select>
            </Field>
            <Field label="Cron (UTC)" hint="e.g. 0 9 * * * = 09:00 daily">
              <Input
                value={jobForm.cron}
                onChange={(event) => setJobForm({ ...jobForm, cron: event.target.value })}
                className="font-mono"
              />
            </Field>
          </div>
          {jobForm.job_type === "workflow" ? (
            <Field label="Workflow">
              <Select
                value={jobForm.workflow_id}
                onChange={(event) => setJobForm({ ...jobForm, workflow_id: event.target.value })}
              >
                <option value="">Select workflow</option>
                {(workflows.data ?? []).map((workflow) => (
                  <option key={workflow.id} value={workflow.id}>
                    {workflow.name}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
        </div>
      </Modal>
    </div>
  );
}
