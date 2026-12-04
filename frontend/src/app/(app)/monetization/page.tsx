"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDownRight,
  BadgeDollarSign,
  CircleDollarSign,
  ExternalLink,
  Handshake,
  Link2,
  Package,
  Plus,
  TrendingUp,
  Wallet,
} from "lucide-react";
import { useMemo, useState } from "react";

import { useBusiness, useToast } from "@/components/providers";
import { StoreOrdersPanel } from "@/components/store-orders";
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
import { get, post } from "@/lib/api";
import type {
  AffiliateLink,
  ExpenseRecord,
  FinancialSummary,
  Partner,
  RevenueRecord,
  Sponsorship,
} from "@/lib/types";
import { apiErrorMessage, currentMonth, formatCurrency, formatPercent, timeAgo } from "@/lib/utils";

type TabKey = "finance" | "store" | "affiliates" | "products" | "sponsorships";

type Product = {
  id: string;
  name: string;
  product_type: string;
  description: string;
  price: string;
  currency: string;
  status: string;
  delivery_url: string;
  created_at: string;
};

export default function MonetizationPage() {
  const { businessId, business } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<TabKey>("finance");
  const [revenueOpen, setRevenueOpen] = useState(false);
  const [expenseOpen, setExpenseOpen] = useState(false);
  const [partnerOpen, setPartnerOpen] = useState(false);
  const [linkOpen, setLinkOpen] = useState(false);
  const [productOpen, setProductOpen] = useState(false);
  const [sponsorOpen, setSponsorOpen] = useState(false);

  const currency = business?.currency ?? "USD";

  const summary = useQuery({
    queryKey: ["finance-summary", businessId],
    queryFn: () => get<FinancialSummary>(`/businesses/${businessId}/finance/summary`),
    enabled: Boolean(businessId),
  });
  const revenue = useQuery({
    queryKey: ["revenue", businessId],
    queryFn: () => get<RevenueRecord[]>(`/businesses/${businessId}/finance/revenue`),
    enabled: Boolean(businessId),
  });
  const expenses = useQuery({
    queryKey: ["expenses", businessId],
    queryFn: () => get<ExpenseRecord[]>(`/businesses/${businessId}/finance/expenses`),
    enabled: Boolean(businessId),
  });
  const partners = useQuery({
    queryKey: ["partners", businessId],
    queryFn: () => get<Partner[]>(`/businesses/${businessId}/monetization/partners`),
    enabled: Boolean(businessId),
  });
  const links = useQuery({
    queryKey: ["affiliate-links", businessId],
    queryFn: () => get<AffiliateLink[]>(`/businesses/${businessId}/monetization/links`),
    enabled: Boolean(businessId),
  });
  const products = useQuery({
    queryKey: ["products", businessId],
    queryFn: () => get<Product[]>(`/businesses/${businessId}/monetization/products`),
    enabled: Boolean(businessId),
  });
  const sponsorships = useQuery({
    queryKey: ["sponsorships", businessId],
    queryFn: () => get<Sponsorship[]>(`/businesses/${businessId}/sponsorships`),
    enabled: Boolean(businessId),
  });

  const [revenueForm, setRevenueForm] = useState({
    source_type: "affiliate",
    description: "",
    amount: "",
    status: "actual",
    period: currentMonth(),
  });
  const [expenseForm, setExpenseForm] = useState({
    category: "software",
    description: "",
    amount: "",
    status: "paid",
    period: currentMonth(),
  });
  const [partnerForm, setPartnerForm] = useState({
    name: "",
    website: "",
    program_url: "",
    commission_note: "",
  });
  const [linkForm, setLinkForm] = useState({
    partner_id: "",
    label: "",
    destination_url: "",
    platform: "",
  });
  const [productForm, setProductForm] = useState({
    name: "",
    product_type: "ebook",
    description: "",
    price: "",
    delivery_url: "",
  });
  const [sponsorForm, setSponsorForm] = useState({
    sponsor_name: "",
    contact_name: "",
    contact_email: "",
    value_estimate: "",
    notes: "",
  });

  const refreshFinance = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["finance-summary", businessId] }),
      queryClient.invalidateQueries({ queryKey: ["revenue", businessId] }),
      queryClient.invalidateQueries({ queryKey: ["expenses", businessId] }),
      queryClient.invalidateQueries({ queryKey: ["dashboard", businessId] }),
    ]);
  };

  const addRevenue = useMutation({
    mutationFn: () =>
      post<RevenueRecord>(`/businesses/${businessId}/finance/revenue`, {
        ...revenueForm,
        currency,
        amount: revenueForm.amount,
      }),
    onSuccess: async () => {
      toast({ title: "Revenue recorded", tone: "success" });
      setRevenueOpen(false);
      setRevenueForm({ ...revenueForm, description: "", amount: "" });
      await refreshFinance();
    },
    onError: (error) =>
      toast({ title: "Could not record revenue", description: apiErrorMessage(error), tone: "error" }),
  });

  const addExpense = useMutation({
    mutationFn: () =>
      post<ExpenseRecord>(`/businesses/${businessId}/finance/expenses`, {
        ...expenseForm,
        currency,
        amount: expenseForm.amount,
      }),
    onSuccess: async () => {
      toast({ title: "Expense recorded", tone: "success" });
      setExpenseOpen(false);
      setExpenseForm({ ...expenseForm, description: "", amount: "" });
      await refreshFinance();
    },
    onError: (error) =>
      toast({ title: "Could not record expense", description: apiErrorMessage(error), tone: "error" }),
  });

  const addPartner = useMutation({
    mutationFn: () => post<Partner>(`/businesses/${businessId}/monetization/partners`, partnerForm),
    onSuccess: async () => {
      toast({ title: "Partner added", tone: "success" });
      setPartnerOpen(false);
      setPartnerForm({ name: "", website: "", program_url: "", commission_note: "" });
      await queryClient.invalidateQueries({ queryKey: ["partners", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not add partner", description: apiErrorMessage(error), tone: "error" }),
  });

  const addLink = useMutation({
    mutationFn: () =>
      post<AffiliateLink>(`/businesses/${businessId}/monetization/links`, {
        ...linkForm,
        destination_url: linkForm.destination_url,
      }),
    onSuccess: async () => {
      toast({ title: "Tracking link created", tone: "success" });
      setLinkOpen(false);
      setLinkForm({ partner_id: "", label: "", destination_url: "", platform: "" });
      await queryClient.invalidateQueries({ queryKey: ["affiliate-links", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not create link", description: apiErrorMessage(error), tone: "error" }),
  });

  const addProduct = useMutation({
    mutationFn: () =>
      post<Product>(`/businesses/${businessId}/monetization/products`, {
        ...productForm,
        currency,
        price: productForm.price,
      }),
    onSuccess: async () => {
      toast({ title: "Product created", tone: "success" });
      setProductOpen(false);
      setProductForm({ name: "", product_type: "ebook", description: "", price: "", delivery_url: "" });
      await queryClient.invalidateQueries({ queryKey: ["products", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not create product", description: apiErrorMessage(error), tone: "error" }),
  });

  const addSponsor = useMutation({
    mutationFn: () =>
      post<Sponsorship>(`/businesses/${businessId}/sponsorships`, {
        ...sponsorForm,
        currency,
        value_estimate: sponsorForm.value_estimate || null,
      }),
    onSuccess: async () => {
      toast({ title: "Sponsorship opportunity added", tone: "success" });
      setSponsorOpen(false);
      setSponsorForm({
        sponsor_name: "",
        contact_name: "",
        contact_email: "",
        value_estimate: "",
        notes: "",
      });
      await queryClient.invalidateQueries({ queryKey: ["sponsorships", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not add sponsorship", description: apiErrorMessage(error), tone: "error" }),
  });

  const requestOutreach = useMutation({
    mutationFn: (id: string) => post<Sponsorship>(`/sponsorships/${id}/request-outreach`),
    onSuccess: async () => {
      toast({
        title: "Outreach submitted for approval",
        description: "Approve it in Approvals before the agent contacts the sponsor.",
        tone: "info",
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["sponsorships", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["approvals"] }),
      ]);
    },
    onError: (error) =>
      toast({ title: "Outreach request failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const monthlyRevenue = useMemo(
    () => (revenue.data ?? []).filter((row) => row.period === currentMonth()),
    [revenue.data],
  );

  if (!businessId) {
    return (
      <Card>
        <EmptyState
          icon={<CircleDollarSign className="size-5" />}
          title="Select a business first"
          description="Revenue and expenses are isolated per business."
        />
      </Card>
    );
  }

  const data = summary.data;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Revenue engine"
        title="Financials & monetization"
        description={`${business?.name ?? "This business"} reports revenue only from recorded data. Projected figures are labeled and never mixed with actuals.`}
        actions={
          <>
            <Button variant="secondary" onClick={() => setExpenseOpen(true)}>
              <ArrowDownRight className="size-4" /> Expense
            </Button>
            <Button onClick={() => setRevenueOpen(true)}>
              <Plus className="size-4" /> Revenue
            </Button>
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Actual revenue"
          value={formatCurrency(data?.actual_revenue ?? 0, currency)}
          hint={`${currentMonth()} · recorded`}
          icon={<TrendingUp className="size-4" />}
          tone="accent"
        />
        <StatCard
          label="Estimated / pending"
          value={formatCurrency(data?.estimated_revenue ?? 0, currency)}
          hint={`Pending ${formatCurrency(data?.pending_revenue ?? 0, currency)}`}
          icon={<CircleDollarSign className="size-4" />}
        />
        <StatCard
          label="Paid expenses"
          value={formatCurrency(data?.expenses_paid ?? 0, currency)}
          hint={`Pending ${formatCurrency(data?.expenses_pending ?? 0, currency)}`}
          icon={<Wallet className="size-4" />}
        />
        <StatCard
          label="Net profit"
          value={formatCurrency(data?.net_profit ?? 0, currency)}
          hint={data?.roi_percent ? `ROI ${formatPercent(Number(data.roi_percent))}` : "ROI appears when costs exist"}
          icon={<BadgeDollarSign className="size-4" />}
          tone={Number(data?.net_profit ?? 0) >= 0 ? "accent" : "danger"}
        />
      </div>

      <Tabs
        tabs={[
          { value: "finance", label: "Ledger", count: revenue.data?.length },
          { value: "store", label: "Store & orders" },
          { value: "affiliates", label: "Affiliates", count: links.data?.length },
          { value: "products", label: "Products", count: products.data?.length },
          { value: "sponsorships", label: "Sponsorships", count: sponsorships.data?.length },
        ]}
        value={tab}
        onChange={(value) => setTab(value as TabKey)}
      />

      {tab === "finance" ? (
        <div className="space-y-4">
          {data?.note ? (
            <p className="rounded-lg border border-white/8 bg-white/[0.02] p-3 text-[10px] leading-relaxed text-slate-500">
              {data.note}
            </p>
          ) : null}
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader
                title="Revenue ledger"
                description={`${monthlyRevenue.length} records this month · all business data`}
              />
              <div className="p-4 pt-2">
                {revenue.isPending ? (
                  <p className="py-4 text-center text-[11px] text-slate-500">Loading…</p>
                ) : (revenue.data ?? []).length === 0 ? (
                  <EmptyState title="No revenue recorded" description="Add actual, pending, estimated, or projected revenue." />
                ) : (
                  <div className="max-h-80 divide-y divide-white/5 overflow-y-auto">
                    {(revenue.data ?? []).map((row) => (
                      <div key={row.id} className="flex items-center gap-3 py-2.5">
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-[11px] font-medium text-slate-200">
                            {row.description || row.source_type.replace(/_/g, " ")}
                          </p>
                          <p className="text-[10px] text-slate-500">
                            {row.period} · {row.source_type.replace(/_/g, " ")}
                          </p>
                        </div>
                        <StatusBadge status={row.status} />
                        <span className="w-24 text-right font-mono text-[11px] text-teal-200">
                          +{formatCurrency(row.amount, row.currency)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </Card>

            <Card>
              <CardHeader title="Expense ledger" description="Paid and pending operating costs." />
              <div className="p-4 pt-2">
                {expenses.isPending ? (
                  <p className="py-4 text-center text-[11px] text-slate-500">Loading…</p>
                ) : (expenses.data ?? []).length === 0 ? (
                  <EmptyState title="No expenses recorded" description="AI usage costs appear automatically through usage records." />
                ) : (
                  <div className="max-h-80 divide-y divide-white/5 overflow-y-auto">
                    {(expenses.data ?? []).map((row) => (
                      <div key={row.id} className="flex items-center gap-3 py-2.5">
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-[11px] font-medium text-slate-200">
                            {row.description || row.category.replace(/_/g, " ")}
                          </p>
                          <p className="text-[10px] text-slate-500">
                            {row.period} · {row.category}
                          </p>
                        </div>
                        <StatusBadge status={row.status} />
                        <span className="w-24 text-right font-mono text-[11px] text-rose-300">
                          −{formatCurrency(row.amount, row.currency)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </Card>
          </div>
        </div>
      ) : null}

      {tab === "store" && businessId ? (
        <StoreOrdersPanel businessId={businessId} products={products.data ?? []} />
      ) : null}

      {tab === "affiliates" ? (
        <div className="grid gap-4 xl:grid-cols-[0.9fr_1.1fr]">
          <Card>
            <CardHeader
              title="Affiliate partners"
              description="Programs and commission terms."
              action={
                <Button size="sm" variant="secondary" onClick={() => setPartnerOpen(true)}>
                  <Plus className="size-3.5" /> Partner
                </Button>
              }
            />
            <div className="p-4 pt-2">
              {partners.isPending ? (
                <p className="py-4 text-center text-[11px] text-slate-500">Loading…</p>
              ) : (partners.data ?? []).length === 0 ? (
                <EmptyState
                  icon={<Handshake className="size-5" />}
                  title="No partners"
                  description="Add an affiliate program to create trackable links."
                />
              ) : (
                <div className="space-y-2">
                  {(partners.data ?? []).map((partner) => (
                    <div key={partner.id} className="rounded-lg border border-white/8 p-3">
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-[11px] font-medium text-white">{partner.name}</p>
                        <StatusBadge status={partner.status} />
                      </div>
                      <p className="mt-0.5 text-[10px] text-slate-500">
                        {partner.commission_note || "Commission terms not recorded"}
                        {partner.cookie_days ? ` · ${partner.cookie_days}d cookie` : ""}
                      </p>
                      {partner.program_url ? (
                        <a
                          href={partner.program_url}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-1 flex items-center gap-1 text-[10px] text-teal-300"
                        >
                          Program <ExternalLink className="size-2.5" />
                        </a>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Tracking links"
              description="First-party redirects record clicks before forwarding."
              action={
                <Button
                  size="sm"
                  onClick={() => setLinkOpen(true)}
                  disabled={(partners.data ?? []).length === 0}
                >
                  <Link2 className="size-3.5" /> New link
                </Button>
              }
            />
            <div className="p-4 pt-2">
              {(links.data ?? []).length === 0 ? (
                <EmptyState title="No links" description="Create trackable links for the content team." />
              ) : (
                <div className="space-y-2">
                  {(links.data ?? []).map((link) => (
                    <div key={link.id} className="rounded-lg border border-white/8 p-3">
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-[11px] font-medium text-white">{link.label}</p>
                        <Badge>{link.platform || "web"}</Badge>
                      </div>
                      <p className="mt-1 truncate font-mono text-[10px] text-teal-300/80">
                        {link.tracking_url}
                      </p>
                      <p className="mt-0.5 truncate text-[10px] text-slate-500">
                        → {link.destination_url}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>
        </div>
      ) : null}

      {tab === "products" ? (
        <Card>
          <CardHeader
            title="Digital products"
            description="Offer catalog used by sales agents and content CTAs."
            action={
              <Button size="sm" onClick={() => setProductOpen(true)}>
                <Plus className="size-3.5" /> Product
              </Button>
            }
          />
          <div className="p-4 pt-3">
            {products.isPending ? (
              <LoadingCard label="Loading products" />
            ) : (products.data ?? []).length === 0 ? (
              <EmptyState
                icon={<Package className="size-5" />}
                title="No products"
                description="Create an ebook, template, course, or service offer."
              />
            ) : (
              <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
                {(products.data ?? []).map((product) => (
                  <div key={product.id} className="rounded-xl border border-white/8 p-4">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-xs font-semibold text-white">{product.name}</p>
                      <StatusBadge status={product.status} />
                    </div>
                    <p className="mt-1 text-[10px] capitalize text-slate-500">
                      {product.product_type.replace(/_/g, " ")}
                    </p>
                    <p className="mt-2 text-lg font-semibold text-teal-200">
                      {formatCurrency(product.price, product.currency)}
                    </p>
                    <p className="mt-1 line-clamp-2 text-[10px] leading-relaxed text-slate-500">
                      {product.description}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>
      ) : null}

      {tab === "sponsorships" ? (
        <Card>
          <CardHeader
            title="Sponsorship pipeline"
            description="Outreach is approval-gated. Nothing is sent to a sponsor without your sign-off."
            action={
              <Button size="sm" onClick={() => setSponsorOpen(true)}>
                <Plus className="size-3.5" /> Opportunity
              </Button>
            }
          />
          <div className="p-4 pt-3">
            {sponsorships.isPending ? (
              <LoadingCard label="Loading sponsorships" />
            ) : (sponsorships.data ?? []).length === 0 ? (
              <EmptyState
                icon={<Handshake className="size-5" />}
                title="No sponsorship pipeline"
                description="Track sponsors, values, and approval-gated outreach."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[680px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-white/8 text-[10px] uppercase tracking-[0.12em] text-slate-500">
                      <th className="py-2.5 font-medium">Sponsor</th>
                      <th className="py-2.5 font-medium">Contact</th>
                      <th className="py-2.5 font-medium">Value</th>
                      <th className="py-2.5 font-medium">Status</th>
                      <th className="py-2.5 text-right font-medium">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(sponsorships.data ?? []).map((sponsor) => (
                      <tr key={sponsor.id} className="border-b border-white/5">
                        <td className="py-3">
                          <p className="font-medium text-slate-200">{sponsor.sponsor_name}</p>
                          <p className="text-[10px] text-slate-500">{timeAgo(sponsor.created_at)}</p>
                        </td>
                        <td className="py-3 text-slate-400">
                          {sponsor.contact_name || "—"}
                          <p className="text-[10px] text-slate-500">{sponsor.contact_email}</p>
                        </td>
                        <td className="py-3 font-mono text-[11px] text-slate-300">
                          {sponsor.value_estimate
                            ? formatCurrency(sponsor.value_estimate, sponsor.currency)
                            : "—"}
                        </td>
                        <td className="py-3">
                          <div className="flex flex-wrap gap-1">
                            <StatusBadge status={sponsor.status} />
                            <Badge>{sponsor.proposal_status.replace(/_/g, " ")}</Badge>
                          </div>
                        </td>
                        <td className="py-3 text-right">
                          {sponsor.status === "identified" || sponsor.status === "draft" ? (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => requestOutreach.mutate(sponsor.id)}
                              loading={requestOutreach.isPending && requestOutreach.variables === sponsor.id}
                            >
                              Request outreach
                            </Button>
                          ) : sponsor.requires_approval ? (
                            <Badge tone="warning">Approval required</Badge>
                          ) : (
                            <span className="text-[10px] text-slate-500">—</span>
                          )}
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
        open={revenueOpen}
        onClose={() => setRevenueOpen(false)}
        title="Record revenue"
        description="Only actual revenue affects net profit. Estimated and projected amounts are tracked separately."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setRevenueOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => addRevenue.mutate()}
              loading={addRevenue.isPending}
              disabled={!revenueForm.amount || Number(revenueForm.amount) < 0}
            >
              Record revenue
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Source">
              <Select
                value={revenueForm.source_type}
                onChange={(event) => setRevenueForm({ ...revenueForm, source_type: event.target.value })}
              >
                {["advertising", "affiliate", "digital_product", "sponsorship", "other"].map((source) => (
                  <option key={source} value={source}>
                    {source.replace(/_/g, " ")}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Status">
              <Select
                value={revenueForm.status}
                onChange={(event) => setRevenueForm({ ...revenueForm, status: event.target.value })}
              >
                {["actual", "pending", "estimated", "projected"].map((status) => (
                  <option key={status} value={status}>
                    {status}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={`Amount (${currency})`}>
              <Input
                type="number"
                min="0"
                step="0.01"
                value={revenueForm.amount}
                onChange={(event) => setRevenueForm({ ...revenueForm, amount: event.target.value })}
              />
            </Field>
            <Field label="Period">
              <Input
                type="month"
                value={revenueForm.period}
                onChange={(event) => setRevenueForm({ ...revenueForm, period: event.target.value })}
              />
            </Field>
          </div>
          <Field label="Description">
            <Input
              value={revenueForm.description}
              onChange={(event) => setRevenueForm({ ...revenueForm, description: event.target.value })}
              placeholder="Affiliate commissions from Tool X"
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={expenseOpen}
        onClose={() => setExpenseOpen(false)}
        title="Record expense"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setExpenseOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => addExpense.mutate()}
              loading={addExpense.isPending}
              disabled={!expenseForm.amount || Number(expenseForm.amount) < 0}
            >
              Record expense
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Category">
              <Select
                value={expenseForm.category}
                onChange={(event) => setExpenseForm({ ...expenseForm, category: event.target.value })}
              >
                {["software", "ai", "contractor", "advertising", "hosting", "other"].map((category) => (
                  <option key={category} value={category}>
                    {category}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Status">
              <Select
                value={expenseForm.status}
                onChange={(event) => setExpenseForm({ ...expenseForm, status: event.target.value })}
              >
                {["paid", "pending"].map((status) => (
                  <option key={status} value={status}>
                    {status}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={`Amount (${currency})`}>
              <Input
                type="number"
                min="0"
                step="0.01"
                value={expenseForm.amount}
                onChange={(event) => setExpenseForm({ ...expenseForm, amount: event.target.value })}
              />
            </Field>
            <Field label="Period">
              <Input
                type="month"
                value={expenseForm.period}
                onChange={(event) => setExpenseForm({ ...expenseForm, period: event.target.value })}
              />
            </Field>
          </div>
          <Field label="Description">
            <Input
              value={expenseForm.description}
              onChange={(event) => setExpenseForm({ ...expenseForm, description: event.target.value })}
              placeholder="Editing software subscription"
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={partnerOpen}
        onClose={() => setPartnerOpen(false)}
        title="Add affiliate partner"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setPartnerOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => addPartner.mutate()}
              loading={addPartner.isPending}
              disabled={partnerForm.name.trim().length < 2}
            >
              Add partner
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Partner name">
            <Input
              value={partnerForm.name}
              onChange={(event) => setPartnerForm({ ...partnerForm, name: event.target.value })}
              placeholder="Tool X Affiliates"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Website">
              <Input
                value={partnerForm.website}
                onChange={(event) => setPartnerForm({ ...partnerForm, website: event.target.value })}
                placeholder="https://example.com"
              />
            </Field>
            <Field label="Program URL">
              <Input
                value={partnerForm.program_url}
                onChange={(event) => setPartnerForm({ ...partnerForm, program_url: event.target.value })}
              />
            </Field>
          </div>
          <Field label="Commission terms">
            <Input
              value={partnerForm.commission_note}
              onChange={(event) => setPartnerForm({ ...partnerForm, commission_note: event.target.value })}
              placeholder="30% recurring for 12 months"
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={linkOpen}
        onClose={() => setLinkOpen(false)}
        title="Create tracking link"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setLinkOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => addLink.mutate()}
              loading={addLink.isPending}
              disabled={!linkForm.partner_id || !linkForm.label || linkForm.destination_url.length < 5}
            >
              Create link
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Partner">
            <Select
              value={linkForm.partner_id}
              onChange={(event) => setLinkForm({ ...linkForm, partner_id: event.target.value })}
            >
              <option value="">Select partner</option>
              {(partners.data ?? []).map((partner) => (
                <option key={partner.id} value={partner.id}>
                  {partner.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Label">
            <Input
              value={linkForm.label}
              onChange={(event) => setLinkForm({ ...linkForm, label: event.target.value })}
              placeholder="Tool X — video description"
            />
          </Field>
          <Field label="Destination URL">
            <Input
              value={linkForm.destination_url}
              onChange={(event) => setLinkForm({ ...linkForm, destination_url: event.target.value })}
              placeholder="https://toolx.example/affiliate?id=123"
            />
          </Field>
          <Field label="Platform">
            <Input
              value={linkForm.platform}
              onChange={(event) => setLinkForm({ ...linkForm, platform: event.target.value })}
              placeholder="youtube"
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={productOpen}
        onClose={() => setProductOpen(false)}
        title="Create digital product"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setProductOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => addProduct.mutate()}
              loading={addProduct.isPending}
              disabled={productForm.name.trim().length < 2}
            >
              Create product
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Name">
            <Input
              value={productForm.name}
              onChange={(event) => setProductForm({ ...productForm, name: event.target.value })}
              placeholder="AI Workflow Starter Kit"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Type">
              <Select
                value={productForm.product_type}
                onChange={(event) => setProductForm({ ...productForm, product_type: event.target.value })}
              >
                {["ebook", "template", "course", "service", "membership"].map((type) => (
                  <option key={type} value={type}>
                    {type}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={`Price (${currency})`}>
              <Input
                type="number"
                min="0"
                step="0.01"
                value={productForm.price}
                onChange={(event) => setProductForm({ ...productForm, price: event.target.value })}
              />
            </Field>
          </div>
          <Field label="Description">
            <Textarea
              value={productForm.description}
              onChange={(event) => setProductForm({ ...productForm, description: event.target.value })}
              className="min-h-20"
            />
          </Field>
          <Field label="Delivery URL">
            <Input
              value={productForm.delivery_url}
              onChange={(event) => setProductForm({ ...productForm, delivery_url: event.target.value })}
              placeholder="https://gumroad.com/l/example"
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={sponsorOpen}
        onClose={() => setSponsorOpen(false)}
        title="Add sponsorship opportunity"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setSponsorOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => addSponsor.mutate()}
              loading={addSponsor.isPending}
              disabled={sponsorForm.sponsor_name.trim().length < 2}
            >
              Add opportunity
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Sponsor">
              <Input
                value={sponsorForm.sponsor_name}
                onChange={(event) => setSponsorForm({ ...sponsorForm, sponsor_name: event.target.value })}
                placeholder="Acme Tools"
              />
            </Field>
            <Field label="Contact name">
              <Input
                value={sponsorForm.contact_name}
                onChange={(event) => setSponsorForm({ ...sponsorForm, contact_name: event.target.value })}
              />
            </Field>
            <Field label="Contact email">
              <Input
                type="email"
                value={sponsorForm.contact_email}
                onChange={(event) => setSponsorForm({ ...sponsorForm, contact_email: event.target.value })}
              />
            </Field>
            <Field label={`Estimated value (${currency})`}>
              <Input
                type="number"
                min="0"
                step="0.01"
                value={sponsorForm.value_estimate}
                onChange={(event) => setSponsorForm({ ...sponsorForm, value_estimate: event.target.value })}
              />
            </Field>
          </div>
          <Field label="Notes">
            <Textarea
              value={sponsorForm.notes}
              onChange={(event) => setSponsorForm({ ...sponsorForm, notes: event.target.value })}
              className="min-h-20"
              placeholder="Why this sponsor fits, deliverables, timeline."
            />
          </Field>
        </div>
      </Modal>
    </div>
  );
}
