"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Building2,
  CalendarClock,
  Check,
  CircleDollarSign,
  Globe2,
  Pencil,
  Plus,
  Target,
  Wallet,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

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
  Progress,
  Select,
  StatusBadge,
  Textarea,
} from "@/components/ui";
import { get, patch, post, put } from "@/lib/api";
import type { Business, FinancialSummary } from "@/lib/types";
import {
  apiErrorMessage,
  cn,
  currentMonth,
  formatCurrency,
  formatDate,
  formatPercent,
} from "@/lib/utils";

type Goal = {
  id: string;
  title: string;
  goal_type: string;
  target_value: string | null;
  current_value: string;
  unit: string;
  period: string;
  due_date: string | null;
  status: string;
};

type Budget = {
  id: string;
  month: string;
  total_amount: string;
  ai_budget: string;
  content_budget: string;
  ads_budget: string;
  spent_amount: string;
  ai_spent: string;
  status: string;
};

const emptyBusiness = {
  name: "",
  description: "",
  niche: "",
  currency: "USD",
  timezone: "UTC",
  status: "active",
};

export default function BusinessesPage() {
  const { businesses, business, businessId, selectBusiness, refreshBusinesses, loading } =
    useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const [createOpen, setCreateOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [budgetOpen, setBudgetOpen] = useState(false);
  const [goalOpen, setGoalOpen] = useState(false);
  const [form, setForm] = useState(emptyBusiness);
  const [budgetForm, setBudgetForm] = useState({
    total_amount: "50",
    ai_budget: "20",
    content_budget: "15",
    ads_budget: "15",
  });
  const [goalForm, setGoalForm] = useState({
    title: "",
    goal_type: "growth",
    target_value: "",
    unit: "subscribers",
    period: "monthly",
  });

  const goals = useQuery({
    queryKey: ["goals", businessId],
    queryFn: () => get<Goal[]>(`/businesses/${businessId}/goals`),
    enabled: Boolean(businessId),
  });
  const budgets = useQuery({
    queryKey: ["budgets", businessId],
    queryFn: () => get<Budget[]>(`/businesses/${businessId}/budgets`),
    enabled: Boolean(businessId),
  });
  const finance = useQuery({
    queryKey: ["finance-summary", businessId],
    queryFn: () => get<FinancialSummary>(`/businesses/${businessId}/finance/summary`),
    enabled: Boolean(businessId),
  });

  const currentBudget = (budgets.data ?? []).find((item) => item.month === currentMonth());
  const budgetUsed = currentBudget
    ? (Number(currentBudget.ai_spent) / Math.max(Number(currentBudget.ai_budget), 1)) * 100
    : 0;

  const createMutation = useMutation({
    mutationFn: () => post<Business>("/businesses", form),
    onSuccess: async (created) => {
      toast({ title: "Business created", description: "AI workforce and workflows initialized.", tone: "success" });
      setCreateOpen(false);
      setForm(emptyBusiness);
      await refreshBusinesses();
      selectBusiness(created.id);
    },
    onError: (error) =>
      toast({ title: "Could not create business", description: apiErrorMessage(error), tone: "error" }),
  });

  const updateMutation = useMutation({
    mutationFn: () =>
      patch<Business>(`/businesses/${businessId}`, {
        name: form.name,
        description: form.description,
        niche: form.niche,
        currency: form.currency,
        timezone: form.timezone,
        status: form.status,
      }),
    onSuccess: async () => {
      toast({ title: "Business updated", tone: "success" });
      setEditOpen(false);
      await refreshBusinesses();
    },
    onError: (error) =>
      toast({ title: "Update failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const budgetMutation = useMutation({
    mutationFn: () =>
      put<Budget>(`/businesses/${businessId}/budgets`, {
        month: currentMonth(),
        ...budgetForm,
      }),
    onSuccess: async () => {
      toast({ title: "Budget saved", description: "AI spend will now be enforced against this budget.", tone: "success" });
      setBudgetOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["budgets", businessId] });
      await queryClient.invalidateQueries({ queryKey: ["finance-summary", businessId] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard", businessId] });
    },
    onError: (error) =>
      toast({ title: "Budget not saved", description: apiErrorMessage(error), tone: "error" }),
  });

  const goalMutation = useMutation({
    mutationFn: () =>
      post<Goal>(`/businesses/${businessId}/goals`, {
        title: goalForm.title,
        goal_type: goalForm.goal_type,
        target_value: goalForm.target_value || null,
        unit: goalForm.unit,
        period: goalForm.period,
      }),
    onSuccess: async () => {
      toast({ title: "Goal added", tone: "success" });
      setGoalOpen(false);
      setGoalForm({ title: "", goal_type: "growth", target_value: "", unit: "subscribers", period: "monthly" });
      await queryClient.invalidateQueries({ queryKey: ["goals", businessId] });
    },
    onError: (error) =>
      toast({ title: "Goal not saved", description: apiErrorMessage(error), tone: "error" }),
  });

  function openEdit() {
    if (!business) return;
    setForm({
      name: business.name,
      description: business.description,
      niche: business.niche,
      currency: business.currency,
      timezone: business.timezone,
      status: business.status,
    });
    setEditOpen(true);
  }

  function openBudget() {
    if (currentBudget) {
      setBudgetForm({
        total_amount: currentBudget.total_amount,
        ai_budget: currentBudget.ai_budget,
        content_budget: currentBudget.content_budget,
        ads_budget: currentBudget.ads_budget,
      });
    }
    setBudgetOpen(true);
  }

  if (loading) return <LoadingCard label="Loading businesses" />;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Portfolio"
        title="Businesses"
        description="Each business runs with an isolated workforce, operating budget, content pipeline, and revenue ledger."
        actions={
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="size-4" /> New business
          </Button>
        }
      />

      {businesses.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Building2 className="size-5" />}
            title="No businesses yet"
            description="Create one to initialize 44 AI employees and the operating workflows."
            action={
              <Button onClick={() => setCreateOpen(true)}>
                <Plus className="size-4" /> Create business
              </Button>
            }
          />
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {businesses.map((item) => {
            const active = item.id === businessId;
            return (
              <Card
                key={item.id}
                className={cn(
                  "panel-hover cursor-pointer p-5",
                  active && "border-teal-300/35 ring-1 ring-teal-300/10",
                )}
                onClick={() => selectBusiness(item.id)}
              >
                <div className="flex items-start justify-between gap-3">
                  <span className="flex size-10 items-center justify-center rounded-xl bg-white/5 text-teal-300">
                    <Building2 className="size-4.5" />
                  </span>
                  <div className="flex items-center gap-2">
                    {active ? <Badge tone="accent">Active</Badge> : null}
                    <StatusBadge status={item.status} />
                  </div>
                </div>
                <h3 className="mt-4 text-base font-semibold text-white">{item.name}</h3>
                <p className="mt-1 line-clamp-2 min-h-8 text-xs leading-relaxed text-slate-400">
                  {item.description || "No description yet."}
                </p>
                <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1.5 text-[10px] text-slate-500">
                  <span className="flex items-center gap-1">
                    <Globe2 className="size-3" /> {item.niche || "General"}
                  </span>
                  <span className="flex items-center gap-1">
                    <CircleDollarSign className="size-3" /> {item.currency}
                  </span>
                  <span className="flex items-center gap-1">
                    <CalendarClock className="size-3" /> {formatDate(item.created_at)}
                  </span>
                </div>
                <div className="mt-4 flex items-center justify-between border-t border-white/8 pt-3">
                  <span className="text-[10px] text-slate-500">
                    {active ? "Currently selected" : "Tap to switch"}
                  </span>
                  <Link
                    href="/"
                    onClick={(event) => event.stopPropagation()}
                    className="flex items-center gap-1 text-[11px] text-teal-300"
                  >
                    Open <ArrowRight className="size-3" />
                  </Link>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {business ? (
        <div className="grid gap-4 xl:grid-cols-[1.2fr_0.8fr]">
          <Card>
            <CardHeader
              title={`${business.name} workspace`}
              description="Operating configuration for the selected business."
              action={
                <Button variant="secondary" size="sm" onClick={openEdit}>
                  <Pencil className="size-3.5" /> Edit
                </Button>
              }
            />
            <div className="p-5">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-white/8 bg-white/[0.02] p-3">
                  <p className="text-[10px] uppercase tracking-[0.14em] text-slate-500">Niche</p>
                  <p className="mt-1 text-xs text-white">{business.niche || "General"}</p>
                </div>
                <div className="rounded-lg border border-white/8 bg-white/[0.02] p-3">
                  <p className="text-[10px] uppercase tracking-[0.14em] text-slate-500">Timezone</p>
                  <p className="mt-1 text-xs text-white">{business.timezone}</p>
                </div>
                <div className="rounded-lg border border-white/8 bg-white/[0.02] p-3">
                  <p className="text-[10px] uppercase tracking-[0.14em] text-slate-500">
                    Actual revenue
                  </p>
                  <p className="mt-1 text-xs text-white">
                    {formatCurrency(finance.data?.actual_revenue, business.currency)}
                  </p>
                </div>
                <div className="rounded-lg border border-white/8 bg-white/[0.02] p-3">
                  <p className="text-[10px] uppercase tracking-[0.14em] text-slate-500">Net profit</p>
                  <p className="mt-1 text-xs text-white">
                    {formatCurrency(finance.data?.net_profit, business.currency)}
                  </p>
                </div>
              </div>
              <p className="mt-4 rounded-lg border border-white/8 bg-black/20 p-3 text-[11px] leading-relaxed text-slate-500">
                {finance.data?.note ??
                  "Financial figures remain empty until revenue or expenses are recorded."}
              </p>
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Operating budget"
              description={`${currentMonth()} · AI, content, and ads allocations.`}
              action={
                <Button variant="secondary" size="sm" onClick={openBudget}>
                  <Wallet className="size-3.5" /> Set budget
                </Button>
              }
            />
            <div className="p-5">
              {currentBudget ? (
                <>
                  <div className="flex items-end justify-between">
                    <p className="text-2xl font-semibold text-white">
                      {formatCurrency(currentBudget.ai_budget, business.currency)}
                    </p>
                    <Badge tone={budgetUsed >= 90 ? "danger" : "accent"}>
                      {formatPercent(budgetUsed)} used
                    </Badge>
                  </div>
                  <Progress
                    value={budgetUsed}
                    tone={budgetUsed >= 90 ? "danger" : budgetUsed >= 75 ? "warning" : "accent"}
                    className="mt-3"
                  />
                  <div className="mt-4 space-y-2 text-[11px]">
                    {[
                      ["AI spend", currentBudget.ai_spent, currentBudget.ai_budget],
                      ["Total spend", currentBudget.spent_amount, currentBudget.total_amount],
                    ].map(([label, spent, total]) => (
                      <div key={label as string} className="flex items-center justify-between">
                        <span className="text-slate-500">{label}</span>
                        <span className="font-mono text-slate-300">
                          {formatCurrency(spent as string, business.currency)} /{" "}
                          {formatCurrency(total as string, business.currency)}
                        </span>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <EmptyState
                  icon={<Wallet className="size-5" />}
                  title="No budget for this month"
                  description="AI tasks will pause for approval until a budget is configured."
                  action={
                    <Button size="sm" onClick={openBudget}>
                      Configure budget
                    </Button>
                  }
                />
              )}
            </div>
          </Card>

          <Card className="xl:col-span-2">
            <CardHeader
              title="Business goals"
              description="Active objectives injected into every agent's context."
              action={
                <Button variant="secondary" size="sm" onClick={() => setGoalOpen(true)}>
                  <Target className="size-3.5" /> Add goal
                </Button>
              }
            />
            <div className="p-5 pt-3">
              {goals.isPending ? (
                <p className="py-6 text-center text-xs text-slate-500">Loading goals…</p>
              ) : (goals.data ?? []).length === 0 ? (
                <EmptyState
                  icon={<Target className="size-5" />}
                  title="No goals defined"
                  description="Give your workforce measurable targets so priorities stay aligned."
                />
              ) : (
                <div className="grid gap-2 sm:grid-cols-2">
                  {goals.data!.map((goal) => {
                    const target = Number(goal.target_value ?? 0);
                    const current = Number(goal.current_value ?? 0);
                    const progress = target > 0 ? (current / target) * 100 : 0;
                    return (
                      <div
                        key={goal.id}
                        className="rounded-lg border border-white/8 bg-white/[0.02] p-3.5"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <p className="text-xs font-medium text-white">{goal.title}</p>
                          <StatusBadge status={goal.status} />
                        </div>
                        <p className="mt-1 text-[10px] capitalize text-slate-500">
                          {goal.goal_type.replace(/_/g, " ")} · {goal.period}
                        </p>
                        <div className="mt-3 flex items-center justify-between text-[10px] text-slate-500">
                          <span>
                            {current} / {target || "—"} {goal.unit}
                          </span>
                          <span>{formatPercent(progress)}</span>
                        </div>
                        <Progress value={progress} className="mt-1.5" />
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </Card>
        </div>
      ) : null}

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create a business"
        description="A dedicated AI workforce and four workflows will be initialized automatically."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => createMutation.mutate()}
              loading={createMutation.isPending}
              disabled={form.name.trim().length < 2}
            >
              <Check className="size-4" /> Create & initialize
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Business name">
            <Input
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
              placeholder="Northstar Media"
            />
          </Field>
          <Field label="Description" hint="What the business does and who it serves.">
            <Textarea
              value={form.description}
              onChange={(event) => setForm({ ...form, description: event.target.value })}
              placeholder="A YouTube-first media brand about practical AI workflows for small teams."
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Niche">
              <Input
                value={form.niche}
                onChange={(event) => setForm({ ...form, niche: event.target.value })}
                placeholder="AI productivity"
              />
            </Field>
            <Field label="Currency">
              <Select
                value={form.currency}
                onChange={(event) => setForm({ ...form, currency: event.target.value })}
              >
                {["USD", "EUR", "GBP", "IDR", "SGD", "AUD", "CAD", "JPY"].map((currency) => (
                  <option key={currency} value={currency}>
                    {currency}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label="Timezone">
            <Input
              value={form.timezone}
              onChange={(event) => setForm({ ...form, timezone: event.target.value })}
              placeholder="UTC"
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={editOpen}
        onClose={() => setEditOpen(false)}
        title="Edit business"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setEditOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => updateMutation.mutate()} loading={updateMutation.isPending}>
              Save changes
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Name">
            <Input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
          </Field>
          <Field label="Description">
            <Textarea
              value={form.description}
              onChange={(event) => setForm({ ...form, description: event.target.value })}
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Niche">
              <Input
                value={form.niche}
                onChange={(event) => setForm({ ...form, niche: event.target.value })}
              />
            </Field>
            <Field label="Status">
              <Select
                value={form.status}
                onChange={(event) => setForm({ ...form, status: event.target.value })}
              >
                {["active", "draft", "paused", "archived"].map((status) => (
                  <option key={status} value={status}>
                    {status}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Currency">
              <Select
                value={form.currency}
                onChange={(event) => setForm({ ...form, currency: event.target.value })}
              >
                {["USD", "EUR", "GBP", "IDR", "SGD", "AUD", "CAD", "JPY"].map((currency) => (
                  <option key={currency} value={currency}>
                    {currency}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Timezone">
              <Input
                value={form.timezone}
                onChange={(event) => setForm({ ...form, timezone: event.target.value })}
              />
            </Field>
          </div>
        </div>
      </Modal>

      <Modal
        open={budgetOpen}
        onClose={() => setBudgetOpen(false)}
        title={`Set budget · ${currentMonth()}`}
        description="AI tasks check this budget before every provider call. Zero or missing budgets pause for approval."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setBudgetOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => budgetMutation.mutate()} loading={budgetMutation.isPending}>
              Save budget
            </Button>
          </div>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          {(
            [
              ["total_amount", "Total budget"],
              ["ai_budget", "AI / provider budget"],
              ["content_budget", "Content budget"],
              ["ads_budget", "Ads budget"],
            ] as const
          ).map(([key, label]) => (
            <Field key={key} label={label}>
              <Input
                type="number"
                min="0"
                step="0.01"
                value={budgetForm[key]}
                onChange={(event) => setBudgetForm({ ...budgetForm, [key]: event.target.value })}
              />
            </Field>
          ))}
        </div>
      </Modal>

      <Modal
        open={goalOpen}
        onClose={() => setGoalOpen(false)}
        title="Add a business goal"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setGoalOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => goalMutation.mutate()}
              loading={goalMutation.isPending}
              disabled={goalForm.title.trim().length < 2}
            >
              Add goal
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Goal title">
            <Input
              value={goalForm.title}
              onChange={(event) => setGoalForm({ ...goalForm, title: event.target.value })}
              placeholder="Reach 10,000 subscribers"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Type">
              <Select
                value={goalForm.goal_type}
                onChange={(event) => setGoalForm({ ...goalForm, goal_type: event.target.value })}
              >
                {["growth", "revenue", "content", "audience", "conversion"].map((type) => (
                  <option key={type} value={type}>
                    {type}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Target value">
              <Input
                type="number"
                value={goalForm.target_value}
                onChange={(event) => setGoalForm({ ...goalForm, target_value: event.target.value })}
              />
            </Field>
            <Field label="Unit">
              <Input
                value={goalForm.unit}
                onChange={(event) => setGoalForm({ ...goalForm, unit: event.target.value })}
              />
            </Field>
            <Field label="Period">
              <Select
                value={goalForm.period}
                onChange={(event) => setGoalForm({ ...goalForm, period: event.target.value })}
              >
                {["weekly", "monthly", "quarterly", "yearly"].map((period) => (
                  <option key={period} value={period}>
                    {period}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        </div>
      </Modal>
    </div>
  );
}
