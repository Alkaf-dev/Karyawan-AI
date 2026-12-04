"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Clock,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { useBusiness, useToast } from "@/components/providers";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  LoadingCard,
  Modal,
  PageHeader,
  StatCard,
  StatusBadge,
  Tabs,
  Textarea,
} from "@/components/ui";
import { get, post } from "@/lib/api";
import type { Approval } from "@/lib/types";
import { apiErrorMessage, timeAgo } from "@/lib/utils";

type TabKey = "pending" | "history";

const riskTone = (risk: string) =>
  risk === "high" ? "danger" : risk === "medium" ? "warning" : "neutral";

export default function ApprovalsPage() {
  const { business, businessId } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<TabKey>("pending");
  const [decision, setDecision] = useState<{ approval: Approval; type: "approved" | "rejected" } | null>(
    null,
  );
  const [note, setNote] = useState("");

  const pending = useQuery({
    queryKey: ["approvals", businessId, "pending"],
    queryFn: () => get<Approval[]>(`/businesses/${businessId}/approvals?status_filter=pending`),
    enabled: Boolean(businessId),
  });
  const approved = useQuery({
    queryKey: ["approvals", businessId, "approved"],
    queryFn: () => get<Approval[]>(`/businesses/${businessId}/approvals?status_filter=approved`),
    enabled: Boolean(businessId),
  });
  const rejected = useQuery({
    queryKey: ["approvals", businessId, "rejected"],
    queryFn: () => get<Approval[]>(`/businesses/${businessId}/approvals?status_filter=rejected`),
    enabled: Boolean(businessId),
  });

  const history = useMemo(
    () =>
      [...(approved.data ?? []), ...(rejected.data ?? [])].sort(
        (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
      ),
    [approved.data, rejected.data],
  );

  const decide = useMutation({
    mutationFn: () =>
      post<Approval>(`/approvals/${decision!.approval.id}/decide`, {
        decision: decision!.type,
        note,
      }),
    onSuccess: async () => {
      toast({
        title: decision!.type === "approved" ? "Approved" : "Rejected",
        description:
          decision!.type === "approved"
            ? "The action is cleared and the task can proceed."
            : "The requester will see your decision note.",
        tone: decision!.type === "approved" ? "success" : "info",
      });
      setDecision(null);
      setNote("");
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["approvals"] }),
        queryClient.invalidateQueries({ queryKey: ["tasks", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard", businessId] }),
      ]);
    },
    onError: (error) =>
      toast({ title: "Decision failed", description: apiErrorMessage(error), tone: "error" }),
  });

  if (!businessId) {
    return (
      <Card>
        <EmptyState
          icon={<ShieldCheck className="size-5" />}
          title="Select a business first"
          description="Approvals are scoped to the active business."
        />
      </Card>
    );
  }

  const pendingRows = pending.data ?? [];
  const highRisk = pendingRows.filter((item) => item.risk_level === "high").length;
  const awaitingBudget = pendingRows.filter((item) => item.action_type === "budget_override").length;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Human control plane"
        title="Approvals"
        description={`High-risk actions for ${business?.name ?? "this business"} pause here. Approving resumes the originating task or workflow when linked.`}
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="Pending" value={pendingRows.length} icon={<Clock className="size-4" />} tone="warning" />
        <StatCard label="High risk" value={highRisk} icon={<ShieldAlert className="size-4" />} tone="danger" />
        <StatCard
          label="Budget overrides"
          value={awaitingBudget}
          icon={<AlertTriangle className="size-4" />}
        />
      </div>

      <Tabs
        tabs={[
          { value: "pending", label: "Pending", count: pendingRows.length },
          { value: "history", label: "Decision history", count: history.length },
        ]}
        value={tab}
        onChange={(value) => setTab(value as TabKey)}
      />

      {tab === "pending" ? (
        pending.isPending ? (
          <LoadingCard label="Loading approvals" />
        ) : pendingRows.length === 0 ? (
          <Card>
            <EmptyState
              icon={<CheckCircle2 className="size-5" />}
              title="Nothing waiting"
              description="Approval-gated actions will appear here with full context."
              action={
                <Link href="/tasks" className="text-xs text-teal-300">
                  Open tasks →
                </Link>
              }
            />
          </Card>
        ) : (
          <div className="space-y-3">
            {pendingRows.map((approval) => (
              <Card key={approval.id} className="p-5">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="flex size-8 items-center justify-center rounded-lg bg-amber-300/10 text-amber-200">
                        <ShieldAlert className="size-4" />
                      </span>
                      <h3 className="text-sm font-semibold text-white">{approval.title}</h3>
                      <StatusBadge status={approval.status} />
                      <Badge tone={riskTone(approval.risk_level)}>{approval.risk_level} risk</Badge>
                      <Badge>{approval.action_type.replace(/_/g, " ")}</Badge>
                    </div>
                    <p className="mt-2 max-w-3xl whitespace-pre-wrap text-[11px] leading-relaxed text-slate-400">
                      {approval.description}
                    </p>
                    {Object.keys(approval.payload ?? {}).length > 0 ? (
                      <pre className="mt-3 max-h-40 overflow-auto rounded-lg border border-white/8 bg-black/30 p-3 text-[10px] leading-relaxed text-slate-400">
                        {JSON.stringify(approval.payload, null, 2)}
                      </pre>
                    ) : null}
                    <div className="mt-3 flex flex-wrap gap-3 text-[10px] text-slate-500">
                      <span>Requested {timeAgo(approval.created_at)}</span>
                      {approval.task_id ? <span>Linked task</span> : null}
                    </div>
                  </div>
                  <div className="flex shrink-0 gap-2">
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => {
                        setDecision({ approval, type: "rejected" });
                        setNote("");
                      }}
                    >
                      <X className="size-3.5" /> Reject
                    </Button>
                    <Button
                      size="sm"
                      onClick={() => {
                        setDecision({ approval, type: "approved" });
                        setNote("");
                      }}
                    >
                      <Check className="size-3.5" /> Approve
                    </Button>
                  </div>
                </div>
              </Card>
            ))}
          </div>
        )
      ) : history.length === 0 ? (
        <Card>
          <EmptyState
            icon={<ShieldCheck className="size-5" />}
            title="No decisions yet"
            description="Approved and rejected requests are retained here for the audit trail."
          />
        </Card>
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-xs">
              <thead>
                <tr className="border-b border-white/8 text-[10px] uppercase tracking-[0.12em] text-slate-500">
                  <th className="px-5 py-3 font-medium">Request</th>
                  <th className="px-3 py-3 font-medium">Type</th>
                  <th className="px-3 py-3 font-medium">Decision</th>
                  <th className="px-3 py-3 font-medium">When</th>
                </tr>
              </thead>
              <tbody>
                {history.map((approval) => (
                  <tr key={approval.id} className="border-b border-white/5">
                    <td className="max-w-[320px] px-5 py-3">
                      <p className="truncate font-medium text-slate-200">{approval.title}</p>
                      {approval.decision_note ? (
                        <p className="mt-0.5 line-clamp-1 text-[10px] text-slate-500">
                          “{approval.decision_note}”
                        </p>
                      ) : null}
                    </td>
                    <td className="px-3 py-3 text-slate-400">
                      {approval.action_type.replace(/_/g, " ")}
                    </td>
                    <td className="px-3 py-3">
                      <StatusBadge status={approval.status} />
                    </td>
                    <td className="px-3 py-3 text-slate-500">
                      {timeAgo(approval.decided_at ?? approval.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <Modal
        open={Boolean(decision)}
        onClose={() => setDecision(null)}
        title={decision?.type === "approved" ? "Approve request" : "Reject request"}
        description={decision?.approval.title}
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setDecision(null)}>
              Cancel
            </Button>
            <Button
              variant={decision?.type === "approved" ? "primary" : "danger"}
              onClick={() => decide.mutate()}
              loading={decide.isPending}
            >
              {decision?.type === "approved" ? "Confirm approval" : "Confirm rejection"}
            </Button>
          </div>
        }
      >
        <div className="space-y-3">
          <p className="rounded-lg border border-white/8 bg-black/20 p-3 text-[11px] leading-relaxed text-slate-400">
            {decision?.approval.description}
          </p>
          <Field label="Decision note" hint="Optional context stored in the audit trail.">
            <Textarea
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder={
                decision?.type === "approved"
                  ? "Approved for this month's campaign."
                  : "Please reduce scope and resubmit with a lower budget."
              }
              className="min-h-20"
            />
          </Field>
        </div>
      </Modal>
    </div>
  );
}
