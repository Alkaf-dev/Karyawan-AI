"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Package, ShoppingCart } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Button, Card, EmptyState, Field, Input, LoadingCard, Modal } from "@/components/ui";
import { api, get } from "@/lib/api";
import type { CheckoutResult, PublicStore } from "@/lib/types";
import { apiErrorMessage, formatCurrency } from "@/lib/utils";

function StoreView() {
  const params = useSearchParams();
  const router = useRouter();
  const slug = params.get("b") ?? "";
  const [selected, setSelected] = useState<PublicStore["products"][number] | null>(null);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");

  const store = useQuery({
    queryKey: ["public-store", slug],
    queryFn: () => get<PublicStore>(`/public/stores/${encodeURIComponent(slug)}`),
    enabled: Boolean(slug),
    retry: false,
  });

  const checkout = useMutation({
    mutationFn: (productId: string) =>
      api<CheckoutResult>(`/public/products/${productId}/checkout`, {
        method: "POST",
        body: JSON.stringify({ buyer_name: name.trim(), buyer_email: email.trim() }),
        retryOn401: false,
      }),
    onSuccess: (result) => {
      if (result.payment_url) {
        window.location.href = result.payment_url;
        return;
      }
      router.push(`/order/?n=${result.order_number}&t=${result.access_token}`);
    },
  });

  if (!slug) {
    return <EmptyState icon={<Package className="size-5" />} title="Toko tidak ditemukan" description="Tautan toko tidak lengkap." />;
  }
  if (store.isPending) return <LoadingCard label="Memuat toko" />;
  if (store.isError || !store.data) {
    return <EmptyState icon={<Package className="size-5" />} title="Toko tidak ditemukan" description="Toko ini belum dibuka atau tautannya salah." />;
  }

  const data = store.data;
  return (
    <>
      <header className="mb-8">
        <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-teal-300/80">Toko resmi</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-white">{data.name}</h1>
        {data.headline ? <p className="mt-2 text-sm text-slate-300">{data.headline}</p> : null}
        {data.description ? <p className="mt-2 max-w-2xl text-xs leading-relaxed text-slate-500">{data.description}</p> : null}
      </header>

      {data.products.length === 0 ? (
        <EmptyState icon={<Package className="size-5" />} title="Belum ada produk" description="Silakan kembali lagi nanti." />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {data.products.map((product) => (
            <Card key={product.id}>
              <div className="flex h-full flex-col p-5">
                <p className="text-[10px] uppercase tracking-wider text-slate-500">
                  {product.product_type.replace(/_/g, " ")}
                </p>
                <p className="mt-1 text-sm font-semibold text-white">{product.name}</p>
                <p className="mt-2 flex-1 whitespace-pre-line text-xs leading-relaxed text-slate-400">
                  {product.description}
                </p>
                <p className="mt-4 text-xl font-semibold text-teal-200">
                  {formatCurrency(product.price, product.currency)}
                </p>
                <Button className="mt-4 w-full" onClick={() => setSelected(product)}>
                  <ShoppingCart className="size-4" /> Beli sekarang
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={selected ? `Beli ${selected.name}` : ""}
        description={selected ? formatCurrency(selected.price, selected.currency) : ""}
        footer={
          <Button
            loading={checkout.isPending}
            disabled={name.trim().length < 2 || !email.includes("@")}
            onClick={() => selected && checkout.mutate(selected.id)}
          >
            Lanjut ke pembayaran
          </Button>
        }
      >
        <div className="space-y-3">
          <Field label="Nama lengkap">
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="Email" hint="Tautan produk dan status pesanan dikirim ke halaman pesanan Anda.">
            <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          {checkout.isError ? (
            <p className="rounded-lg border border-rose-400/25 bg-rose-400/10 px-3 py-2 text-xs text-rose-200">
              {apiErrorMessage(checkout.error)}
            </p>
          ) : null}
        </div>
      </Modal>
    </>
  );
}

export default function StorePage() {
  return (
    <main className="mx-auto min-h-screen max-w-5xl px-5 py-12">
      <Suspense fallback={<LoadingCard label="Memuat toko" />}>
        <StoreView />
      </Suspense>
      <p className="mt-16 text-center text-[10px] text-slate-600">Didukung oleh Karyawan AI</p>
    </main>
  );
}
