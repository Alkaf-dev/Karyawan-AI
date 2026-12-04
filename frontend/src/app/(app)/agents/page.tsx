"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  BrainCircuit,
  Gauge,
  Pause,
  Play,
  Plus,
  Search,
  ShieldCheck,
  UserRoundCog,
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
  Progress,
  Select,
  StatCard,
  StatusBadge,
  Textarea,
} from "@/components/ui";
import { get, patch, post } from "@/lib/api";
import type { Agent, Department } from "@/lib/types";
import { apiErrorMessage, cn } from "@/lib/utils";

type AgentPerformance = {
  id: string;
  period: string;
  tasks_completed: number;
  tasks_failed: number;
  avg_duration_ms: number;
  total_cost_usd: string;
  quality_score: string;
  business_impact_score: string;
};

const emptyAgent = {
  name: "",
  role_title: "",
  role_key: "",
  description: "",
  department_key: "",
  seniority: "specialist",
  permission_level: 1,
  capabilities: "",
};

export default function AgentsPage() {
  const { business, businessId } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [department, setDepartment] = useState("all");
  const [status, setStatus] = useState("all");
  const [selected, setSelected] = useState<Agent | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState(emptyAgent);
  const [draft, setDraft] = useState({ provider: "", model: "", temperature: "0.4", system_prompt: "" });

  const departments = useQuery({
    queryKey: ["departments"],
    queryFn: () => get<Department[]>("/departments"),
  });
  const agents = useQuery({
    queryKey: ["agents", businessId],
    queryFn: () => get<Agent[]>(`/agents?business_id=${businessId}`),
    enabled: Boolean(businessId),
  });
  const performance = useQuery({
    queryKey: ["agent-performance", selected?.id, businessId],
    queryFn: () =>
      get<AgentPerformance[]>(`/agents/${selected!.id}/performance?business_id=${businessId}`),
    enabled: Boolean(selected?.id && businessId),
  });

  const departmentName = useMemo(() => {
    const map = new Map((departments.data ?? []).map((item) => [item.id, item.name]));
    return (id: string | null) => (id ? map.get(id) ?? "Department" : "Shared workforce");
  }, [departments.data]);

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (agents.data ?? []).filter((agent) => {
      if (department !== "all" && agent.department_id !== department) return false;
      if (status !== "all" && agent.status !== status) return false;
      if (!term) return true;
      return (
        agent.name.toLowerCase().includes(term) ||
        agent.role_title.toLowerCase().includes(term) ||
        agent.role_key.toLowerCase().includes(term) ||
        agent.description.toLowerCase().includes(term)
      );
    });
  }, [agents.data, department, status, search]);

  const grouped = useMemo(() => {
    const map = new Map<string, Agent[]>();
    for (const agent of filtered) {
      const key = agent.department_id ?? "shared";
      map.set(key, [...(map.get(key) ?? []), agent]);
    }
    return [...map.entries()];
  }, [filtered]);

  const activeCount = (agents.data ?? []).filter((agent) => agent.status === "active").length;
  const autonomousCount = (agents.data ?? []).filter((agent) => agent.permission_level === 3).length;

  const toggle = useMutation({
    mutationFn: ({ id, nextStatus }: { id: string; nextStatus: string }) =>
      post<Agent>(`/agents/${id}/${nextStatus === "paused" ? "pause" : "resume"}`),
    onSuccess: async (updated) => {
      toast({ title: `${updated.name} ${updated.status}`, tone: "success" });
      setSelected((current) => (current?.id === updated.id ? updated : current));
      await queryClient.invalidateQueries({ queryKey: ["agents", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not change status", description: apiErrorMessage(error), tone: "error" }),
  });

  const saveAgent = useMutation({
    mutationFn: () =>
      patch<Agent>(`/agents/${selected!.id}`, {
        provider: draft.provider,
        model: draft.model,
        temperature: draft.temperature,
        system_prompt: draft.system_prompt || undefined,
      }),
    onSuccess: async (updated) => {
      toast({ title: "Agent configuration saved", tone: "success" });
      setSelected(updated);
      await queryClient.invalidateQueries({ queryKey: ["agents", businessId] });
    },
    onError: (error) =>
      toast({ title: "Save failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const createAgent = useMutation({
    mutationFn: () =>
      post<Agent>("/agents", {
        name: form.name,
        role_title: form.role_title,
        role_key: form.role_key || form.role_title.toLowerCase().replace(/[^a-z0-9]+/g, "_"),
        business_id: businessId,
        department_key: form.department_key || null,
        description: form.description,
        seniority: form.seniority,
        permission_level: Number(form.permission_level),
        capabilities: form.capabilities
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean),
      }),
    onSuccess: async () => {
      toast({ title: "AI employee added", tone: "success" });
      setCreateOpen(false);
      setForm(emptyAgent);
      await queryClient.invalidateQueries({ queryKey: ["agents", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not add agent", description: apiErrorMessage(error), tone: "error" }),
  });

  function openAgent(agent: Agent) {
    setSelected(agent);
    setDraft({
      provider: agent.provider ?? "",
      model: agent.model ?? "",
      temperature: agent.temperature ?? "0.4",
      system_prompt: "",
    });
  }

  if (!businessId) {
    return (
      <Card>
        <EmptyState
          icon={<Bot className="size-5" />}
          title="Select a business first"
          description="AI employees are provisioned per business when it is created."
        />
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="AI workforce"
        title="AI employees"
        description={`${business?.name ?? "This business"} runs a structured org of specialists. Permission level 3 roles always require human approval.`}
        actions={
          <Button variant="secondary" onClick={() => setCreateOpen(true)}>
            <Plus className="size-4" /> New agent
          </Button>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Headcount" value={agents.data?.length ?? "—"} icon={<UserRoundCog className="size-4" />} tone="accent" />
        <StatCard label="Active" value={activeCount} icon={<Bot className="size-4" />} />
        <StatCard
          label="Level 3 autonomy"
          value={autonomousCount}
          hint="Every high-risk action pauses for approval"
          icon={<ShieldCheck className="size-4" />}
          tone="warning"
        />
        <StatCard
          label="Departments"
          value={new Set((agents.data ?? []).map((item) => item.department_id).filter(Boolean)).size}
          icon={<BrainCircuit className="size-4" />}
        />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-52 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-slate-500" />
          <Input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search by name, role, or capability"
            className="h-9 pl-9 text-xs"
          />
        </div>
        <Select
          value={department}
          onChange={(event) => setDepartment(event.target.value)}
          className="h-9 w-44 text-xs"
        >
          <option value="all">All departments</option>
          {(departments.data ?? []).map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </Select>
        <Select
          value={status}
          onChange={(event) => setStatus(event.target.value)}
          className="h-9 w-36 text-xs"
        >
          <option value="all">All statuses</option>
          {["active", "paused", "busy", "offline"].map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </Select>
      </div>

      {agents.isPending ? (
        <LoadingCard label="Loading the workforce" />
      ) : filtered.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Bot className="size-5" />}
            title="No agents match"
            description="Adjust the filters or add a custom specialist."
          />
        </Card>
      ) : (
        <div className="space-y-5">
          {grouped.map(([departmentId, items]) => (
            <Card key={departmentId}>
              <div className="flex items-center justify-between border-b border-white/8 px-5 py-3">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-300">
                  {departmentId === "shared" ? "Shared workforce" : departmentName(departmentId)}
                </p>
                <span className="text-[10px] text-slate-500">{items.length} agents</span>
              </div>
              <div className="grid gap-2 p-4 sm:grid-cols-2 xl:grid-cols-3">
                {items.map((agent) => (
                  <button
                    key={agent.id}
                    type="button"
                    onClick={() => openAgent(agent)}
                    className="group rounded-xl border border-white/8 bg-white/[0.015] p-4 text-left transition hover:border-teal-300/25 hover:bg-teal-300/[0.025]"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <span
                          className={cn(
                            "flex size-9 items-center justify-center rounded-lg text-xs font-bold",
                            agent.status === "active"
                              ? "bg-teal-300/10 text-teal-200"
                              : "bg-white/5 text-slate-400",
                          )}
                        >
                          {agent.name
                            .split(" ")
                            .map((part) => part[0])
                            .slice(0, 2)
                            .join("")}
                        </span>
                        <div className="min-w-0">
                          <p className="truncate text-xs font-semibold text-white">{agent.name}</p>
                          <p className="truncate text-[10px] text-slate-500">{agent.role_title}</p>
                        </div>
                      </div>
                      <StatusBadge status={agent.status} />
                    </div>
                    <p className="mt-3 line-clamp-2 min-h-8 text-[11px] leading-relaxed text-slate-400">
                      {agent.description}
                    </p>
                    <div className="mt-3 flex flex-wrap items-center gap-1.5">
                      <Badge tone={agent.permission_level === 3 ? "warning" : "neutral"}>
                        L{agent.permission_level}
                      </Badge>
                      <Badge>{agent.seniority}</Badge>
                      {(agent.capabilities ?? []).slice(0, 1).map((capability) => (
                        <Badge key={String(capability)} tone="accent">
                          {String(capability).replace(/_/g, " ")}
                        </Badge>
                      ))}
                    </div>
                  </button>
                ))}
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        wide
        title={
          selected ? (
            <span className="flex items-center gap-2">
              {selected.name} <StatusBadge status={selected.status} />
            </span>
          ) : (
            "Agent"
          )
        }
        description={selected?.role_title}
      >
        {selected ? (
          <div className="space-y-5">
            <p className="rounded-lg border border-white/8 bg-black/20 p-3 text-[11px] leading-relaxed text-slate-400">
              {selected.description}
            </p>

            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-lg border border-white/8 p-3">
                <p className="text-[10px] uppercase tracking-[0.14em] text-slate-500">Permission</p>
                <p className="mt-1 text-sm text-white">Level {selected.permission_level}</p>
              </div>
              <div className="rounded-lg border border-white/8 p-3">
                <p className="text-[10px] uppercase tracking-[0.14em] text-slate-500">Reports to</p>
                <p className="mt-1 truncate text-sm text-white">
                  {selected.reports_to_role_key?.replace(/_/g, " ") ?? "Owner"}
                </p>
              </div>
              <div className="rounded-lg border border-white/8 p-3">
                <p className="text-[10px] uppercase tracking-[0.14em] text-slate-500">Max tasks / run</p>
                <p className="mt-1 text-sm text-white">{selected.max_tasks_per_run}</p>
              </div>
            </div>

            <div>
              <p className="mb-2 flex items-center gap-2 text-xs font-medium text-slate-300">
                <Gauge className="size-3.5" /> Performance history
              </p>
              {performance.isPending ? (
                <p className="text-[11px] text-slate-500">Loading…</p>
              ) : (performance.data ?? []).length === 0 ? (
                <p className="rounded-lg border border-dashed border-white/10 p-3 text-[11px] text-slate-500">
                  No performance records yet. Metrics appear after the agent completes work.
                </p>
              ) : (
                <div className="space-y-2">
                  {performance.data!.map((row) => {
                    const total = row.tasks_completed + row.tasks_failed;
                    const success = total ? (row.tasks_completed / total) * 100 : 0;
                    return (
                      <div key={row.id} className="rounded-lg border border-white/8 p-3">
                        <div className="flex items-center justify-between text-[11px]">
                          <span className="text-slate-400">{row.period}</span>
                          <span className="text-slate-300">
                            {row.tasks_completed}/{total} · ${Number(row.total_cost_usd).toFixed(4)}
                          </span>
                        </div>
                        <Progress
                          value={success}
                          tone={success >= 80 ? "accent" : success >= 50 ? "warning" : "danger"}
                          className="mt-2"
                        />
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="border-t border-white/8 pt-4">
              <p className="mb-3 flex items-center gap-2 text-xs font-medium text-slate-300">
                <BrainCircuit className="size-3.5" /> Model configuration
              </p>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Provider override" hint="Blank inherits the default provider.">
                  <Input
                    value={draft.provider}
                    onChange={(event) => setDraft({ ...draft, provider: event.target.value })}
                    placeholder="openai"
                    className="h-9 text-xs"
                  />
                </Field>
                <Field label="Model override" hint="Blank inherits the agent's default model.">
                  <Input
                    value={draft.model}
                    onChange={(event) => setDraft({ ...draft, model: event.target.value })}
                    placeholder="gpt-4o-mini"
                    className="h-9 text-xs"
                  />
                </Field>
                <Field label="Temperature">
                  <Input
                    type="number"
                    min="0"
                    max="2"
                    step="0.1"
                    value={draft.temperature}
                    onChange={(event) => setDraft({ ...draft, temperature: event.target.value })}
                    className="h-9 text-xs"
                  />
                </Field>
                <Field label="Capabilities">
                  <div className="flex min-h-9 flex-wrap items-center gap-1 rounded-lg border border-white/10 bg-black/25 px-2 py-1.5">
                    {(selected.capabilities ?? []).map((capability) => (
                      <Badge key={String(capability)} tone="accent">
                        {String(capability).replace(/_/g, " ")}
                      </Badge>
                    ))}
                  </div>
                </Field>
              </div>
              <Field
                label="Additional system prompt"
                hint="Optional. Appended to this agent's role instructions."
                className="mt-3"
              >
                <Textarea
                  value={draft.system_prompt}
                  onChange={(event) => setDraft({ ...draft, system_prompt: event.target.value })}
                  className="min-h-20 text-xs"
                  placeholder="Extra constraints, brand voice, or escalation rules…"
                />
              </Field>
              <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
                <Button
                  variant={selected.status === "paused" ? "secondary" : "danger"}
                  size="sm"
                  loading={toggle.isPending}
                  onClick={() =>
                    toggle.mutate({
                      id: selected.id,
                      nextStatus: selected.status === "paused" ? "active" : "paused",
                    })
                  }
                >
                  {selected.status === "paused" ? <Play className="size-3.5" /> : <Pause className="size-3.5" />}
                  {selected.status === "paused" ? "Resume agent" : "Pause agent"}
                </Button>
                <div className="flex gap-2">
                  <Button variant="ghost" size="sm" onClick={() => setSelected(null)}>
                    Close
                  </Button>
                  <Button size="sm" loading={saveAgent.isPending} onClick={() => saveAgent.mutate()}>
                    Save configuration
                  </Button>
                </div>
              </div>
            </div>
          </div>
        ) : null}
      </Modal>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Add an AI employee"
        description="Custom specialists join this business only. Default 44 roles are provisioned automatically."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => createAgent.mutate()}
              loading={createAgent.isPending}
              disabled={form.name.trim().length < 2 || form.role_title.trim().length < 2}
            >
              Add agent
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Name">
              <Input
                value={form.name}
                onChange={(event) => setForm({ ...form, name: event.target.value })}
                placeholder="Avery"
              />
            </Field>
            <Field label="Role title">
              <Input
                value={form.role_title}
                onChange={(event) => setForm({ ...form, role_title: event.target.value })}
                placeholder="Conversion Copywriter"
              />
            </Field>
          </div>
          <Field label="Role key" hint="Optional machine key. Generated from the title if blank.">
            <Input
              value={form.role_key}
              onChange={(event) => setForm({ ...form, role_key: event.target.value })}
              placeholder="conversion_copywriter"
            />
          </Field>
          <Field label="Description">
            <Textarea
              value={form.description}
              onChange={(event) => setForm({ ...form, description: event.target.value })}
              placeholder="Writes conversion-focused landing page and email copy."
              className="min-h-20"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Department">
              <Select
                value={form.department_key}
                onChange={(event) => setForm({ ...form, department_key: event.target.value })}
              >
                <option value="">No department</option>
                {(departments.data ?? []).map((item) => (
                  <option key={item.id} value={item.key}>
                    {item.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Permission level">
              <Select
                value={form.permission_level}
                onChange={(event) =>
                  setForm({ ...form, permission_level: Number(event.target.value) })
                }
              >
                <option value={1}>1 · internal only</option>
                <option value={2}>2 · external with approval</option>
                <option value={3}>3 · high-risk, always approved</option>
              </Select>
            </Field>
          </div>
          <Field label="Capabilities" hint="Comma separated, e.g. copywriting, seo, email.">
            <Input
              value={form.capabilities}
              onChange={(event) => setForm({ ...form, capabilities: event.target.value })}
              placeholder="copywriting, seo"
            />
          </Field>
        </div>
      </Modal>
    </div>
  );
}
