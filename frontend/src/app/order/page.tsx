"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Clock, Download, XCircle } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { Button, Card, EmptyState, LoadingCard } from "@/components/ui";
import { get } from "@/lib/api";
import type { CheckoutResult } from "@/lib/types";
import { formatCurrency, formatDateTime } from "@/lib/utils";

const STATUS_COPY: Record<string, { label: string; tone: string }> = {
  pending: { label: "Menunggu pembayaran", tone: "text-amber-200" },
  paid: { label: "Lunas", tone: "text-emerald-200" },
  expired: { label: "Kedaluwarsa", tone: "text-rose-200" },
  failed: { label: "Gagal", tone: "text-rose-200" },
  canceled: { label: "Dibatalkan", tone: "text-rose-200" },
  refunded: { label: "Dikembalikan", tone: "text-slate-300" },
};

function OrderView() {
  const params = useSearchParams();
  const number = params.get("n") ?? "";
  const token = params.get("t") ?? "";

  const order = useQuery({
    queryKey: ["public-order", number, token],
    queryFn: () => get<CheckoutResult>(`/public/orders/${encodeURIComponent(number)}?t=${encodeURIComponent(token)}`),
    enabled: Boolean(number && token),
    retry: false,
    // Poll while unpaid so the page flips to "paid" as soon as the webhook/confirmation lands.
    refetchInterval: (query) => (query.state.data?.status === "pending" ? 10_000 : false),
  });

  if (!number || !token) {
    return <EmptyState icon={<XCircle className="size-5" />} title="Pesanan tidak ditemukan" description="Tautan pesanan tidak lengkap." />;
  }
  if (order.isPending) return <LoadingCard label="Memuat pesanan" />;
  if (order.isError || !order.data) {
    return <EmptyState icon={<XCircle className="size-5" />} title="Pesanan tidak ditemukan" description="Periksa kembali tautan pesanan Anda." />;
  }

  const data = order.data;
  const copy = STATUS_COPY[data.status] ?? { label: data.status, tone: "text-slate-300" };
  const Icon = data.status === "paid" ? CheckCircle2 : data.status === "pending" ? Clock : XCircle;

  return (
    <Card>
      <div className="space-y-5 p-6">
        <div className="flex items-center gap-3">
          <Icon className={`size-6 ${copy.tone}`} />
          <div>
            <p className={`text-sm font-semibold ${copy.tone}`}>{copy.label}</p>
            <p className="font-mono text-[11px] text-slate-500">{data.order_number}</p>
          </div>
        </div>

        <div className="rounded-xl border border-white/8 p-4 text-xs text-slate-300">
          <p className="text-white">{data.item_name}</p>
          <p className="mt-1 text-lg font-semibold text-teal-200">{formatCurrency(data.amount, data.currency)}</p>
          {data.paid_at ? <p className="mt-1 text-slate-500">Dibayar {formatDateTime(data.paid_at)}</p> : null}
          {data.status === "pending" && data.expires_at ? (
            <p className="mt-1 text-slate-500">Bayar sebelum {formatDateTime(data.expires_at)}</p>
          ) : null}
        </div>

        {data.status === "pending" && data.payment_url ? (
          <Button className="w-full" onClick={() => (window.location.href = data.payment_url)}>
            Bayar sekarang
          </Button>
        ) : null}

        {data.status === "pending" && data.instructions ? (
          <div className="space-y-2 text-xs text-slate-300">
            <p>
              Lakukan pembayaran sesuai petunjuk berikut dan cantumkan nomor pesanan{" "}
              <span className="font-mono text-white">{data.order_number}</span> pada berita transfer. Halaman ini
              diperbarui otomatis setelah pembayaran dikonfirmasi penjual.
            </p>
            <pre className="whitespace-pre-wrap rounded-lg border border-white/10 bg-black/30 p-3 font-sans text-slate-200">
              {data.instructions}
            </pre>
          </div>
        ) : null}

        {data.status === "paid" && data.delivery_url ? (
          <a href={data.delivery_url} target="_blank" rel="noopener noreferrer" className="block">
            <Button className="w-full">
              <Download className="size-4" /> Unduh / akses produk
            </Button>
          </a>
        ) : null}

        <p className="text-[10px] leading-relaxed text-slate-600">
          Simpan tautan halaman ini. Anda dapat membukanya kembali kapan saja untuk melihat status dan mengakses produk.
        </p>
      </div>
    </Card>
  );
}

export default function OrderPage() {
  return (
    <main className="mx-auto min-h-screen max-w-md px-5 py-12">
      <Suspense fallback={<LoadingCard label="Memuat pesanan" />}>
        <OrderView />
      </Suspense>
    </main>
  );
}
