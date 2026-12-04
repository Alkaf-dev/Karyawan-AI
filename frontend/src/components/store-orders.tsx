"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, ExternalLink, Receipt, Store } from "lucide-react";
import { useState } from "react";

import { useToast } from "@/components/providers";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  LoadingCard,
  StatusBadge,
  Textarea,
} from "@/components/ui";
import { get, patch, post, put } from "@/lib/api";
import type { Order, StoreSettings } from "@/lib/types";
import { apiErrorMessage, formatCurrency, timeAgo } from "@/lib/utils";

type Product = {
  id: string;
  name: string;
  price: string;
  currency: string;
  status: string;
  delivery_url: string;
};

export function StoreOrdersPanel({ businessId, products }: { businessId: string; products: Product[] }) {
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const store = useQuery({
    queryKey: ["store-settings", businessId],
    queryFn: () => get<StoreSettings>(`/businesses/${businessId}/store`),
  });
  const orders = useQuery({
    queryKey: ["business-orders", businessId],
    queryFn: () => get<Order[]>(`/businesses/${businessId}/orders?limit=100`),
    refetchInterval: 30_000,
  });

  const [draft, setDraft] = useState<Partial<StoreSettings> | null>(null);
  const form = { ...store.data, ...draft } as StoreSettings;

  const save = useMutation({
    mutationFn: () =>
      put<StoreSettings>(`/businesses/${businessId}/store`, {
        enabled: Boolean(form.enabled),
        headline: form.headline ?? "",
        payment_instructions: form.payment_instructions ?? "",
      }),
    onSuccess: () => {
      setDraft(null);
      toast({ title: "Store saved", tone: "success" });
      queryClient.invalidateQueries({ queryKey: ["store-settings", businessId] });
    },
    onError: (error) => toast({ title: "Could not save store", description: apiErrorMessage(error), tone: "error" }),
  });

  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      patch(`/monetization/products/${id}`, { status }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["products", businessId] }),
    onError: (error) => toast({ title: "Could not update product", description: apiErrorMessage(error), tone: "error" }),
  });

  const confirm = useMutation({
    mutationFn: (orderId: string) => post<Order>(`/businesses/${businessId}/orders/${orderId}/confirm`),
    onSuccess: () => {
      toast({ title: "Payment confirmed", description: "Sale and revenue recorded.", tone: "success" });
      queryClient.invalidateQueries({ queryKey: ["business-orders", businessId] });
      queryClient.invalidateQueries({ queryKey: ["finance-summary", businessId] });
      queryClient.invalidateQueries({ queryKey: ["revenue", businessId] });
    },
    onError: (error) => toast({ title: "Could not confirm", description: apiErrorMessage(error), tone: "error" }),
  });

  const cancel = useMutation({
    mutationFn: (orderId: string) => post<Order>(`/businesses/${businessId}/orders/${orderId}/cancel`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["business-orders", businessId] }),
  });

  if (store.isPending) return <LoadingCard label="Loading store" />;

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title="Public store"
          description="Buyers pay from this page without an account. Paid orders automatically create a sale and an actual revenue record."
          action={
            store.data?.enabled ? (
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    navigator.clipboard?.writeText(store.data.store_url);
                    toast({ title: "Store link copied", tone: "success" });
                  }}
                >
                  <Copy className="size-3.5" /> Copy link
                </Button>
                <a href={store.data.store_url} target="_blank" rel="noopener noreferrer">
                  <Button size="sm" variant="outline">
                    <ExternalLink className="size-3.5" /> Open
                  </Button>
                </a>
              </div>
            ) : null
          }
        />
        <div className="grid gap-4 p-5 md:grid-cols-2">
          <div className="space-y-3">
            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={Boolean(form.enabled)}
                onChange={(e) => setDraft({ ...draft, enabled: e.target.checked })}
              />
              Store is open to the public
            </label>
            <Field label="Headline">
              <Input
                value={form.headline ?? ""}
                onChange={(e) => setDraft({ ...draft, headline: e.target.value })}
                placeholder="Templates and guides that save you hours"
              />
            </Field>
            <p className="text-[11px] text-slate-500">
              Payment method: <Badge tone="accent">{store.data?.payment_provider}</Badge>
              {store.data?.payment_provider === "manual"
                ? " · free; confirm each order after the money arrives."
                : " · orders settle automatically."}
            </p>
          </div>
          <Field
            label="Payment instructions"
            hint="Shown to buyers for manual payments, e.g. bank account number and name, or a QRIS image link."
          >
            <Textarea
              value={form.payment_instructions ?? ""}
              onChange={(e) => setDraft({ ...draft, payment_instructions: e.target.value })}
              placeholder={"BCA 1234567890 a.n. Nama Anda\nAtau QRIS: https://..."}
            />
          </Field>
        </div>
        <div className="flex justify-end p-5 pt-0">
          <Button size="sm" loading={save.isPending} disabled={!draft} onClick={() => save.mutate()}>
            Save store
          </Button>
        </div>
      </Card>

      <Card>
        <CardHeader
          title="Products on sale"
          description="Only active products appear in the store. Activating needs a price and a delivery URL (download, course or file link)."
        />
        <div className="p-4 pt-3">
          {products.length === 0 ? (
            <EmptyState icon={<Store className="size-5" />} title="No products yet" description="Create a product in the Products tab first." />
          ) : (
            <div className="divide-y divide-white/5">
              {products.map((product) => (
                <div key={product.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <div className="min-w-0">
                    <p className="text-xs font-medium text-white">{product.name}</p>
                    <p className="text-[11px] text-slate-500">
                      {formatCurrency(product.price, product.currency)}
                      {product.delivery_url ? "" : " · no delivery URL"}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={product.status} />
                    {product.status === "active" ? (
                      <Button size="sm" variant="secondary" onClick={() => setStatus.mutate({ id: product.id, status: "draft" })}>
                        Unpublish
                      </Button>
                    ) : (
                      <Button size="sm" onClick={() => setStatus.mutate({ id: product.id, status: "active" })}>
                        Publish
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </Card>

      <Card>
        <CardHeader title="Orders" description="Refreshes every 30 seconds." />
        <div className="p-4 pt-3">
          {orders.isPending ? (
            <LoadingCard label="Loading orders" />
          ) : (orders.data ?? []).length === 0 ? (
            <EmptyState icon={<Receipt className="size-5" />} title="No orders yet" description="Share your store link in content and bios." />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="text-[10px] uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Order</th>
                    <th className="py-2 pr-3">Product</th>
                    <th className="py-2 pr-3">Buyer</th>
                    <th className="py-2 pr-3">Amount</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Created</th>
                    <th className="py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {(orders.data ?? []).map((order) => (
                    <tr key={order.id} className="text-slate-300">
                      <td className="py-2 pr-3 font-mono text-[11px]">{order.order_number}</td>
                      <td className="py-2 pr-3">{String(order.meta?.product_name ?? "")}</td>
                      <td className="py-2 pr-3">
                        {order.buyer_name}
                        <span className="block text-[10px] text-slate-500">{order.buyer_email}</span>
                      </td>
                      <td className="py-2 pr-3">{formatCurrency(order.amount, order.currency)}</td>
                      <td className="py-2 pr-3">
                        <StatusBadge status={order.status} />
                      </td>
                      <td className="py-2 pr-3 text-slate-500">{timeAgo(order.created_at)}</td>
                      <td className="py-2 text-right">
                        {order.provider === "manual" && ["pending", "expired"].includes(order.status) ? (
                          <div className="flex justify-end gap-1.5">
                            <Button
                              size="sm"
                              loading={confirm.isPending && confirm.variables === order.id}
                              onClick={() => confirm.mutate(order.id)}
                            >
                              Confirm paid
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => cancel.mutate(order.id)}>
                              Cancel
                            </Button>
                          </div>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}
