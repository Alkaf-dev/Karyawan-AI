"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  ArrowUpRight,
  Bot,
  CheckCircle2,
  CircleDollarSign,
  Clock3,
  Command,
  Mic,
  Plus,
  Rocket,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Users,
  Wallet,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { useBusiness, useToast } from "@/components/providers";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Input,
  LoadingCard,
  PageHeader,
  Progress,
  StatCard,
  StatusBadge,
} from "@/components/ui";
import { get, post } from "@/lib/api";
import type {
  AIPerformance,
  ContentPerformance,
  Dashboard,
  Task,
} from "@/lib/types";
import {
  apiErrorMessage,
  formatCompact,
  formatCurrency,
  formatPercent,
  timeAgo,
} from "@/lib/utils";

type CommandResult = {
  interpreted_type: string;
  status: string;
  summary: string;
  task_ids: string[];
};

export default function DashboardPage() {
  const { business, businessId, loading: businessesLoading } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [quickCommand, setQuickCommand] = useState("");

  const dashboard = useQuery({
    queryKey: ["dashboard", businessId],
    queryFn: () => get<Dashboard>(`/analytics/dashboard?business_id=${businessId}`),
    enabled: Boolean(businessId),
  });
  const performance = useQuery({
    queryKey: ["ai-performance", businessId],
    queryFn: () => get<AIPerformance[]>(`/analytics/ai-performance?business_id=${businessId}`),
    enabled: Boolean(businessId),
  });
  const content = useQuery({
    queryKey: ["content-performance", businessId],
    queryFn: () =>
      get<ContentPerformance>(`/analytics/content-performance?business_id=${businessId}`),
    enabled: Boolean(businessId),
  });
  const tasks = useQuery({
    queryKey: ["tasks", businessId, "recent"],
    queryFn: () => get<Task[]>(`/businesses/${businessId}/tasks?limit=6`),
    enabled: Boolean(businessId),
  });

  const runCommand = useMutation({
    mutationFn: (command: string) =>
      post<CommandResult>("/command", { command, business_id: businessId, auto_execute: true }),
    onSuccess: async (result) => {
      toast({
        title: `Command accepted · ${result.interpreted_type.replace(/_/g, " ")}`,
        description: result.summary,
        tone: result.status === "completed" ? "success" : "info",
      });
      setQuickCommand("");
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["dashboard", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["tasks", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["approvals"] }),
      ]);
    },
    onError: (error) =>
      toast({ title: "Command failed", description: apiErrorMessage(error), tone: "error" }),
  });

  if (businessesLoading) return <LoadingCard label="Loading your workspace" />;

  if (!business) {
    return (
      <div className="mx-auto max-w-3xl">
        <PageHeader
          eyebrow="First boot"
          title="Create your first business"
          description="A business is the container for its own AI workforce, budgets, content, channels, and revenue ledger."
        />
        <Card className="mt-6 overflow-hidden">
          <div className="grid gap-8 p-6 sm:grid-cols-[1.2fr_0.8fr] sm:p-8">
            <div>
              <Badge tone="accent">Initialize the operating system</Badge>
              <h2 className="mt-4 text-xl font-semibold text-white">
                Your AI company starts with a brief.
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-slate-400">
                Karyawan AI will assign 44 specialists, create four operating workflows, and
                structure budgets, content, social, and monetization around the new business.
              </p>
              <div className="mt-5 space-y-2.5">
                {[
                  "Research and strategy pipeline",
                  "YouTube-first content production",
                  "Weekly executive reporting",
                  "Budget and approval guardrails",
                ].map((item) => (
                  <div key={item} className="flex items-center gap-2 text-xs text-slate-300">
                    <CheckCircle2 className="size-3.5 text-teal-300" />
                    {item}
                  </div>
                ))}
              </div>
              <Link href="/businesses">
                <Button className="mt-6">
                  <Plus className="size-4" /> Create business
                </Button>
              </Link>
            </div>
            <div className="rounded-xl border border-white/8 bg-black/20 p-5">
              <Rocket className="size-6 text-teal-300" />
              <p className="mt-4 text-xs font-medium text-white">What happens next</p>
              <ol className="mt-3 space-y-3 text-[11px] leading-relaxed text-slate-400">
                <li>
                  <span className="text-teal-300">01</span> Define your niche and goals
                </li>
                <li>
                  <span className="text-teal-300">02</span> Set the monthly AI budget
                </li>
                <li>
                  <span className="text-teal-300">03</span> Run your first executive report
                </li>
                <li>
                  <span className="text-teal-300">04</span> Connect a real channel when ready
                </li>
              </ol>
            </div>
          </div>
        </Card>
      </div>
    );
  }

  if (dashboard.isPending) return <LoadingCard label="Assembling mission control" />;
  if (dashboard.isError) {
    return <ErrorState message={apiErrorMessage(dashboard.error)} onRetry={() => dashboard.refetch()} />;
  }

  const data = dashboard.data;
  const budget = data.budget_consumption_percent ? Number(data.budget_consumption_percent) : 0;
  const financeChart = [
    { name: "Actual", value: Number(data.actual_revenue), fill: "#5eead4" },
    { name: "Estimated", value: Number(data.estimated_revenue), fill: "#38bdf8" },
    { name: "Pending", value: Number(data.pending_revenue), fill: "#fbbf24" },
    { name: "Expenses", value: Number(data.expenses), fill: "#fb7185" },
  ];

  const contentData = Object.entries(content.data?.by_status ?? {}).map(([status, count]) => ({
    name: status.replace(/_/g, " "),
    count,
  }));

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Mission control"
        title={`${business.name} at a glance`}
        description={data.currency_note}
        actions={
          <>
            <Link href="/command">
              <Button variant="secondary">
                <Command className="size-4" /> Command center
              </Button>
            </Link>
            <Link href="/tasks">
              <Button>
                <Sparkles className="size-4" /> Delegate a task
              </Button>
            </Link>
          </>
        }
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard
          label="Actual revenue"
          value={formatCurrency(data.actual_revenue, business.currency)}
          hint={`${formatCurrency(data.estimated_revenue, business.currency)} estimated`}
          icon={<CircleDollarSign className="size-4" />}
          tone="accent"
        />
        <StatCard
          label="Net profit"
          value={formatCurrency(data.net_profit, business.currency)}
          hint={`${formatCurrency(data.expenses, business.currency)} expenses`}
          icon={<TrendingUp className="size-4" />}
        />
        <StatCard
          label="Workforce"
          value={`${data.agents_busy}/${data.agents_total}`}
          hint="Agents active / assigned"
          icon={<Bot className="size-4" />}
        />
        <StatCard
          label="Needs approval"
          value={data.approvals_pending}
          hint={data.approvals_pending ? "High-risk actions waiting" : "Queue is clear"}
          icon={<ShieldCheck className="size-4" />}
          tone={data.approvals_pending ? "warning" : "default"}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.5fr_1fr]">
        <Card className="overflow-hidden">
          <CardHeader
            title="Financial truth"
            description="Only recorded, status-labelled amounts. Estimates are never presented as cash."
            action={
              <Badge tone="neutral">
                <Wallet className="size-3" /> {data.currency_note.includes("USD") ? "USD" : business.currency}
              </Badge>
            }
          />
          <div className="h-[250px] px-2 pb-4 pt-3">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={financeChart} margin={{ top: 12, right: 18, left: 4, bottom: 0 }}>
                <CartesianGrid stroke="rgba(148,210,189,0.08)" vertical={false} />
                <XAxis
                  dataKey="name"
                  tick={{ fill: "#8aa09a", fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: "#8aa09a", fontSize: 10 }}
                  axisLine={false}
                  tickLine={false}
                  width={48}
                  tickFormatter={(value) => `$${formatCompact(value)}`}
                />
                <Tooltip
                  cursor={{ fill: "rgba(94,234,212,0.05)" }}
                  contentStyle={{
                    background: "#0c1317",
                    border: "1px solid rgba(148,210,189,0.2)",
                    borderRadius: 10,
                    fontSize: 12,
                    color: "#e8f0ee",
                  }}
                  formatter={(value) => [formatCurrency(Number(value ?? 0), business.currency), ""]}
                />
                <Bar dataKey="value" radius={[6, 6, 0, 0]}>
                  {financeChart.map((entry) => (
                    <Cell key={entry.name} fill={entry.fill} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="grid grid-cols-3 gap-px border-t border-white/8 bg-white/5">
            {[
              ["Tasks completed", data.tasks_completed],
              ["Published assets", data.published_content],
              ["Followers", formatCompact(data.followers_total)],
            ].map(([label, value]) => (
              <div key={label} className="bg-[#0b1115] px-4 py-3">
                <p className="text-[10px] uppercase tracking-[0.14em] text-slate-500">{label}</p>
                <p className="mt-1 text-sm font-semibold text-white">{value}</p>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Budget discipline"
            description="AI spend is checked before every provider call."
          />
          <div className="p-5">
            <div className="flex items-end justify-between">
              <div>
                <p className="text-3xl font-semibold text-white">{formatPercent(budget)}</p>
                <p className="mt-1 text-[11px] text-slate-500">of monthly AI budget consumed</p>
              </div>
              <Badge tone={budget >= 90 ? "danger" : budget >= 75 ? "warning" : "success"}>
                {budget >= 90 ? "Critical" : budget >= 75 ? "Watch" : "Healthy"}
              </Badge>
            </div>
            <Progress
              className="mt-4"
              value={budget}
              tone={budget >= 90 ? "danger" : budget >= 75 ? "warning" : "accent"}
            />
            <div className="mt-5 grid grid-cols-2 gap-3">
              <div className="rounded-lg border border-white/8 bg-white/[0.025] p-3">
                <ClosestIcon />
                <p className="mt-2 text-[10px] uppercase tracking-[0.14em] text-slate-500">
                  Connected accounts
                </p>
                <p className="text-sm font-semibold text-white">{data.connected_accounts}</p>
              </div>
              <div className="rounded-lg border border-white/8 bg-white/[0.025] p-3">
                <Clock3 className="size-4 text-slate-400" />
                <p className="mt-2 text-[10px] uppercase tracking-[0.14em] text-slate-500">
                  Running tasks
                </p>
                <p className="text-sm font-semibold text-white">{data.tasks_running}</p>
              </div>
            </div>
            <div className="mt-4 rounded-lg border border-amber-300/15 bg-amber-300/[0.04] p-3">
              <p className="text-[11px] leading-relaxed text-amber-100/80">
                Provider failures or missing credentials surface as blocked tasks — never as fake
                completions.
              </p>
            </div>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Delegate from the command line"
          description="Ask for an executive report, market research, a content calendar, or a launch plan."
          action={
            <Link href="/command" className="text-[11px] text-teal-300">
              Full console <ArrowUpRight className="inline size-3" />
            </Link>
          }
        />
        <form
          className="flex flex-col gap-2 p-5 sm:flex-row"
          onSubmit={(event) => {
            event.preventDefault();
            if (quickCommand.trim().length >= 3) runCommand.mutate(quickCommand.trim());
          }}
        >
          <div className="relative flex-1">
            <Sparkles className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-teal-300/60" />
            <Input
              value={quickCommand}
              onChange={(event) => setQuickCommand(event.target.value)}
              placeholder='e.g. "Give me an executive report" or "Prepare 5 YouTube ideas about AI workflows"'
              className="h-11 pl-9"
            />
          </div>
          <Button type="submit" loading={runCommand.isPending} className="h-11">
            Run command <ArrowRight className="size-4" />
          </Button>
        </form>
        <div className="flex flex-wrap gap-2 px-5 pb-5">
          {[
            "Give me an executive report",
            "Research the AI productivity niche",
            "Create a content calendar for next month",
            "Review this month's revenue",
          ].map((prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => setQuickCommand(prompt)}
              className="rounded-full border border-white/8 bg-white/[0.03] px-2.5 py-1 text-[10px] text-slate-400 transition hover:border-teal-300/25 hover:text-teal-200"
            >
              {prompt}
            </button>
          ))}
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-[1.25fr_0.75fr]">
        <Card>
          <CardHeader
            title="Agent performance"
            description="Derived from recorded executions and cost logs."
            action={
              <Link href="/agents" className="text-[11px] text-teal-300">
                Workforce <ArrowUpRight className="inline size-3" />
              </Link>
            }
          />
          <div className="p-5 pt-3">
            {performance.isPending ? (
              <p className="py-8 text-center text-xs text-slate-500">Loading performance…</p>
            ) : (performance.data ?? []).length === 0 ? (
              <EmptyState
                icon={<Bot className="size-5" />}
                title="No executions yet"
                description="Run a task and agent performance will appear here."
                action={
                  <Link href="/tasks">
                    <Button size="sm" variant="secondary">
                      Open tasks
                    </Button>
                  </Link>
                }
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[520px] text-left text-xs">
                  <thead>
                    <tr className="text-[10px] uppercase tracking-[0.14em] text-slate-500">
                      <th className="pb-2 font-medium">Employee</th>
                      <th className="pb-2 text-right font-medium">Runs</th>
                      <th className="pb-2 text-right font-medium">Success</th>
                      <th className="pb-2 text-right font-medium">Avg time</th>
                      <th className="pb-2 text-right font-medium">Cost</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/5">
                    {performance.data!.slice(0, 6).map((row) => (
                      <tr key={row.agent_id}>
                        <td className="py-2.5">
                          <p className="font-medium text-white">{row.name}</p>
                          <p className="text-[10px] text-slate-500">{row.role}</p>
                        </td>
                        <td className="py-2.5 text-right text-slate-300">{row.executions}</td>
                        <td className="py-2.5 text-right">
                          <span className={row.success_rate >= 90 ? "text-emerald-300" : "text-amber-300"}>
                            {formatPercent(row.success_rate)}
                          </span>
                        </td>
                        <td className="py-2.5 text-right text-slate-400">
                          {(row.avg_duration_ms / 1000).toFixed(1)}s
                        </td>
                        <td className="py-2.5 text-right font-mono text-[11px] text-slate-400">
                          {formatCurrency(row.cost_usd)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Content pipeline"
            description={`${content.data?.published_posts ?? 0} published platform posts.`}
          />
          <div className="p-5 pt-2">
            {contentData.length === 0 ? (
              <EmptyState
                icon={<Mic className="size-5" />}
                title="No content projects"
                description="Start a project in the content studio to build your pipeline."
                action={
                  <Link href="/content">
                    <Button size="sm" variant="secondary">
                      Open studio
                    </Button>
                  </Link>
                }
              />
            ) : (
              <div className="h-44">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={contentData}
                      dataKey="count"
                      nameKey="name"
                      innerRadius={46}
                      outerRadius={68}
                      paddingAngle={3}
                      stroke="none"
                    >
                      {contentData.map((entry, index) => (
                        <Cell
                          key={entry.name}
                          fill={["#5eead4", "#38bdf8", "#fbbf24", "#fb7185", "#bef264", "#a78bfa"][
                            index % 6
                          ]}
                        />
                      ))}
                    </Pie>
                    <Tooltip
                      contentStyle={{
                        background: "#0c1317",
                        border: "1px solid rgba(148,210,189,0.2)",
                        borderRadius: 10,
                        fontSize: 12,
                      }}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            )}
            <div className="mt-2 space-y-1.5">
              {contentData.map((entry, index) => (
                <div key={entry.name} className="flex items-center justify-between text-[11px]">
                  <span className="flex items-center gap-2 capitalize text-slate-400">
                    <span
                      className="size-1.5 rounded-full"
                      style={{
                        background: ["#5eead4", "#38bdf8", "#fbbf24", "#fb7185", "#bef264", "#a78bfa"][
                          index % 6
                        ],
                      }}
                    />
                    {entry.name}
                  </span>
                  <span className="text-slate-300">{entry.count}</span>
                </div>
              ))}
            </div>
          </div>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader
            title="Latest tasks"
            description="Assignments and their real execution status."
            action={
              <Link href="/tasks" className="text-[11px] text-teal-300">
                All tasks <ArrowUpRight className="inline size-3" />
              </Link>
            }
          />
          <div className="p-5 pt-3">
            {tasks.isPending ? (
              <p className="py-6 text-center text-xs text-slate-500">Loading tasks…</p>
            ) : (tasks.data ?? []).length === 0 ? (
              <EmptyState
                icon={<CheckCircle2 className="size-5" />}
                title="No tasks yet"
                description="Use the command center or create a task manually."
              />
            ) : (
              <div className="space-y-2">
                {tasks.data!.map((task) => (
                  <Link
                    key={task.id}
                    href="/tasks"
                    className="flex items-center gap-3 rounded-lg border border-white/6 bg-white/[0.02] px-3 py-2.5 transition hover:border-teal-300/20"
                  >
                    <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-white/5">
                      <CheckCircle2 className="size-3.5 text-slate-400" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-xs font-medium text-slate-200">{task.title}</p>
                      <p className="text-[10px] text-slate-500">
                        {task.task_type.replace(/_/g, " ")} · {timeAgo(task.created_at)}
                      </p>
                    </div>
                    <StatusBadge status={task.status} />
                  </Link>
                ))}
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Agent activity stream"
            description="Recent execution logs from your workforce."
          />
          <div className="p-5 pt-3">
            {data.recent_activity.length === 0 ? (
              <p className="py-8 text-center text-xs text-slate-500">
                No agent activity recorded yet.
              </p>
            ) : (
              <div className="relative space-y-4 before:absolute before:bottom-1 before:left-[5px] before:top-1 before:w-px before:bg-white/10">
                {data.recent_activity.map((activity, index) => (
                  <div key={`${activity.at}-${index}`} className="relative pl-6">
                    <span
                      className={`absolute left-0 top-1.5 size-[11px] rounded-full border-2 border-[#0c1317] ${
                        activity.status === "success" ? "bg-teal-300" : "bg-rose-400"
                      }`}
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-xs font-medium text-white">{activity.agent}</p>
                      <Badge tone={activity.status === "success" ? "success" : "danger"}>
                        {activity.step}
                      </Badge>
                      <span className="text-[10px] text-slate-500">{timeAgo(activity.at)}</span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-slate-400">
                      {activity.summary || "Execution recorded."}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

function ClosestIcon() {
  return (
    <span className="flex size-7 items-center justify-center rounded-md bg-white/5">
      <Users className="size-3.5 text-slate-400" />
    </span>
  );
}
