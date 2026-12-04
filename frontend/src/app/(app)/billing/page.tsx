"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CreditCard, Crown, Receipt, Users } from "lucide-react";
import { useState } from "react";

import { useAuth, useToast } from "@/components/providers";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  LoadingCard,
  Modal,
  PageHeader,
  StatCard,
  StatusBadge,
} from "@/components/ui";
import { get, post } from "@/lib/api";
import type { BillingSummary, CheckoutResult, Entitlements, Order, Plan } from "@/lib/types";
import { apiErrorMessage, formatCurrency, formatDate, timeAgo } from "@/lib/utils";

function planFeatures(plan: Plan) {
  const limits = plan.limits ?? {};
  return [
    limits.max_businesses == null ? "Unlimited businesses" : `${limits.max_businesses} business(es)`,
    limits.max_ai_budget_usd == null
      ? "Unlimited AI budget"
      : `AI budget up to $${limits.max_ai_budget_usd}/month per business`,
    limits.autopilot ? "Daily content autopilot" : "Manual runs only",
    "Public store & checkout",
  ];
}

export default function BillingPage() {
  const { user } = useAuth();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [checkout, setCheckout] = useState<CheckoutResult | null>(null);

  const plans = useQuery({ queryKey: ["plans"], queryFn: () => get<Plan[]>("/billing/plans") });
  const me = useQuery({ queryKey: ["billing-me"], queryFn: () => get<Entitlements>("/billing/me") });
  const orders = useQuery({
    queryKey: ["billing-orders"],
    queryFn: () => get<Order[]>("/billing/orders"),
    enabled: !user?.is_superuser,
  });

  const buy = useMutation({
    mutationFn: (planKey: string) => post<CheckoutResult>("/billing/checkout", { plan_key: planKey }),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["billing-orders"] });
      if (result.payment_url) {
        window.location.href = result.payment_url;
        return;
      }
      setCheckout(result);
    },
    onError: (error) => toast({ title: "Checkout failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const ent = me.data;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Account"
        title="Plan & billing"
        description="Your plan sets how many businesses you run, the AI budget ceiling and whether the autopilot runs every day."
      />

      {me.isPending ? (
        <LoadingCard label="Loading plan" />
      ) : ent ? (
        <div className="grid gap-3 sm:grid-cols-3">
          <StatCard
            label="Current plan"
            value={ent.plan_name}
            hint={<StatusBadge status={ent.status} />}
            icon={<Crown className="size-4" />}
            tone="accent"
          />
          <StatCard
            label="Businesses"
            value={`${ent.businesses_used} / ${ent.limits.max_businesses ?? "∞"}`}
            icon={<Users className="size-4" />}
          />
          <StatCard
            label={ent.status === "trialing" ? "Trial ends" : "Renews / ends"}
            value={ent.current_period_end ? formatDate(ent.current_period_end) : "—"}
            hint={ent.current_period_end ? timeAgo(ent.current_period_end) : "No end date"}
            icon={<CreditCard className="size-4" />}
          />
        </div>
      ) : null}

      {user?.is_superuser ? <AdminBilling /> : null}

      {!user?.is_superuser ? (
        <div className="grid gap-3 md:grid-cols-3">
          {(plans.data ?? []).map((plan) => {
            const current = ent?.plan_key === plan.key && ent.status !== "expired";
            return (
              <Card key={plan.key} className={current ? "ring-1 ring-teal-300/40" : undefined}>
                <div className="p-5">
                  <div className="flex items-center justify-between">
                    <p className="text-sm font-semibold text-white">{plan.name}</p>
                    {current ? <Badge tone="accent">Current</Badge> : null}
                  </div>
                  <p className="mt-3 text-2xl font-semibold text-teal-200">
                    {Number(plan.price) > 0 ? formatCurrency(plan.price, plan.currency) : "Free"}
                    {Number(plan.price) > 0 ? (
                      <span className="text-xs font-normal text-slate-500"> / {plan.interval_days} days</span>
                    ) : null}
                  </p>
                  <p className="mt-2 text-xs leading-relaxed text-slate-400">{plan.description}</p>
                  <ul className="mt-4 space-y-1.5">
                    {planFeatures(plan).map((feature) => (
                      <li key={feature} className="flex items-start gap-2 text-xs text-slate-300">
                        <Check className="mt-0.5 size-3.5 shrink-0 text-teal-300" /> {feature}
                      </li>
                    ))}
                  </ul>
                  {Number(plan.price) > 0 ? (
                    <Button
                      className="mt-5 w-full"
                      variant={current ? "secondary" : "primary"}
                      loading={buy.isPending && buy.variables === plan.key}
                      onClick={() => buy.mutate(plan.key)}
                    >
                      {current ? "Renew" : "Upgrade"}
                    </Button>
                  ) : null}
                </div>
              </Card>
            );
          })}
        </div>
      ) : null}

      {!user?.is_superuser ? (
        <Card>
          <CardHeader title="Payment history" />
          <div className="p-4 pt-3">
            {(orders.data ?? []).length === 0 ? (
              <EmptyState icon={<Receipt className="size-5" />} title="No payments yet" description="Upgrades appear here." />
            ) : (
              <OrderTable orders={orders.data ?? []} />
            )}
          </div>
        </Card>
      ) : null}

      <Modal
        open={Boolean(checkout)}
        onClose={() => setCheckout(null)}
        title="Complete your payment"
        description={checkout ? `${checkout.item_name} · ${formatCurrency(checkout.amount, checkout.currency)}` : ""}
      >
        {checkout ? (
          <div className="space-y-3 text-xs text-slate-300">
            <p>
              Order <span className="font-mono text-white">{checkout.order_number}</span>. Pay using the
              instructions below and include the order number in the transfer note. Your plan activates as
              soon as the payment is confirmed.
            </p>
            <pre className="whitespace-pre-wrap rounded-lg border border-white/10 bg-black/30 p-3 font-sans text-slate-200">
              {checkout.instructions}
            </pre>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}

function OrderTable({ orders, onConfirm, confirming }: { orders: Order[]; onConfirm?: (id: string) => void; confirming?: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead className="text-[10px] uppercase tracking-wider text-slate-500">
          <tr>
            <th className="py-2 pr-3">Order</th>
            <th className="py-2 pr-3">Item</th>
            <th className="py-2 pr-3">Buyer</th>
            <th className="py-2 pr-3">Amount</th>
            <th className="py-2 pr-3">Status</th>
            <th className="py-2 pr-3">Created</th>
            {onConfirm ? <th className="py-2" /> : null}
          </tr>
        </thead>
        <tbody className="divide-y divide-white/5">
          {orders.map((order) => (
            <tr key={order.id} className="text-slate-300">
              <td className="py-2 pr-3 font-mono text-[11px]">{order.order_number}</td>
              <td className="py-2 pr-3">
                {String(order.meta?.product_name ?? order.meta?.plan_name ?? order.plan_key)}
              </td>
              <td className="py-2 pr-3">{order.buyer_email}</td>
              <td className="py-2 pr-3">{formatCurrency(order.amount, order.currency)}</td>
              <td className="py-2 pr-3">
                <StatusBadge status={order.status} />
              </td>
              <td className="py-2 pr-3 text-slate-500">{timeAgo(order.created_at)}</td>
              {onConfirm ? (
                <td className="py-2 text-right">
                  {order.status !== "paid" && order.provider === "manual" && order.status !== "canceled" ? (
                    <Button size="sm" loading={confirming === order.id} onClick={() => onConfirm(order.id)}>
                      Confirm paid
                    </Button>
                  ) : null}
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AdminBilling() {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const summary = useQuery({
    queryKey: ["billing-admin-summary"],
    queryFn: () => get<BillingSummary>("/billing/admin/summary"),
  });
  const orders = useQuery({
    queryKey: ["billing-admin-orders"],
    queryFn: () => get<Order[]>("/billing/admin/orders?limit=100"),
  });
  const confirm = useMutation({
    mutationFn: (id: string) => post<Order>(`/billing/admin/orders/${id}/confirm`),
    onSuccess: () => {
      toast({ title: "Payment confirmed", description: "The subscription is now active.", tone: "success" });
      queryClient.invalidateQueries({ queryKey: ["billing-admin-orders"] });
      queryClient.invalidateQueries({ queryKey: ["billing-admin-summary"] });
    },
    onError: (error) => toast({ title: "Could not confirm", description: apiErrorMessage(error), tone: "error" }),
  });
  const data = summary.data;

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-4">
        <StatCard label="Paid subscribers" value={data?.active_subscriptions ?? "—"} tone="accent" />
        <StatCard label="On trial" value={data?.trialing_subscriptions ?? "—"} />
        <StatCard label="Collected this month" value={data ? formatCurrency(data.paid_this_month, data.currency) : "—"} />
        <StatCard
          label="Awaiting payment"
          value={data?.pending_orders ?? "—"}
          tone={data?.pending_orders ? "warning" : "default"}
        />
      </div>
      <Card>
        <CardHeader
          title="Subscription orders"
          description="Manual transfers need your confirmation after the money arrives. Midtrans orders settle automatically."
        />
        <div className="p-4 pt-3">
          {orders.isPending ? (
            <LoadingCard label="Loading orders" />
          ) : (orders.data ?? []).length === 0 ? (
            <EmptyState icon={<Receipt className="size-5" />} title="No subscription orders yet" description="Share the sign-up page to get your first customers." />
          ) : (
            <OrderTable
              orders={orders.data ?? []}
              onConfirm={(id) => confirm.mutate(id)}
              confirming={confirm.isPending ? confirm.variables : undefined}
            />
          )}
        </div>
      </Card>
    </div>
  );
}
