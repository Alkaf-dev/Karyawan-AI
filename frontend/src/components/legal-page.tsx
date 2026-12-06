import Link from "next/link";
import type { ReactNode } from "react";

export function LegalPage({ title, updated, children }: { title: string; updated: string; children: ReactNode }) {
  return (
    <main className="mx-auto max-w-3xl px-5 py-12 text-sm leading-7 text-slate-700 dark:text-slate-300">
      <Link href="/" className="text-xs font-medium text-slate-500 hover:underline">
        ← Karyawan AI
      </Link>
      <h1 className="mt-4 text-3xl font-semibold text-slate-900 dark:text-white">{title}</h1>
      <p className="mt-1 text-xs text-slate-500">Terakhir diperbarui: {updated}</p>
      <div className="mt-8 space-y-6 [&_h2]:mt-8 [&_h2]:text-lg [&_h2]:font-semibold [&_h2]:text-slate-900 dark:[&_h2]:text-white [&_ul]:list-disc [&_ul]:pl-6 [&_a]:underline">
        {children}
      </div>
      <p className="mt-12 border-t pt-6 text-xs text-slate-500">
        <Link href="/privacy">Kebijakan Privasi</Link> · <Link href="/terms">Ketentuan Layanan</Link>
      </p>
    </main>
  );
}
