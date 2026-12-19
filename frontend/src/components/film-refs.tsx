"use client";

// The verified hadith and Qur'an texts an episode's script cites (R1, R2, ...), for the ustadz to check.
import { Copy } from "lucide-react";

import { useToast } from "@/components/providers";
import { Badge, Button } from "@/components/ui";
import type { FilmRef } from "@/lib/film-types";

function RefCard({ item }: { item: FilmRef }) {
  const { toast } = useToast();
  const quran = item.collection === "quran";
  const copyText = item.search_text || item.arabic.split(/\s+/).slice(0, 12).join(" ");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(copyText);
      toast({ title: "Teks Arab disalin", description: "Tempel di kolom pencarian Maktabah Syamilah.", tone: "success" });
    } catch {
      toast({ title: "Tidak bisa menyalin", description: "Salin manual dari teks Arab.", tone: "error" });
    }
  };

  return (
    <details className="rounded-xl border border-white/8 p-3 text-xs text-slate-300">
      <summary className="flex cursor-pointer flex-wrap items-center gap-2">
        <span className="font-mono text-sm text-teal-200">{item.key}</span>
        <span className="font-medium text-slate-100">{item.label}</span>
        {item.grade ? <Badge tone="success">{item.grade}</Badge> : null}
        <span className="basis-full text-slate-400">{item.summary}</span>
      </summary>
      <div className="mt-3 space-y-3">
        {item.book ? <p className="text-[11px] text-slate-500">{quran ? item.book : `Kitab: ${item.book}`}</p> : null}
        <p dir="rtl" lang="ar" className="whitespace-pre-line text-base leading-loose text-slate-100">
          {item.arabic}
        </p>
        {item.indonesian ? (
          <p className="whitespace-pre-line leading-relaxed">{item.indonesian}</p>
        ) : (
          <p className="text-amber-300">Terjemahan Indonesia tidak tersedia di pustaka untuk nomor ini.</p>
        )}
        {quran ? null : (
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" onClick={copy}>
              <Copy className="size-3.5" /> Salin teks Arab untuk Syamilah
            </Button>
            {item.collection === "muslim" ? (
              <span className="text-[10px] text-slate-500">
                Nomor Muslim di pustaka ini bisa berbeda dengan cetakan Abdul Baqi; cocokkan lewat teks Arab.
              </span>
            ) : null}
          </div>
        )}
      </div>
    </details>
  );
}

export function FilmRefs({ refs }: { refs: FilmRef[] | null }) {
  if (refs === null) {
    return (
      <p className="text-xs text-slate-500">
        Naskah ini ditulis sebelum pustaka hadits dipakai, jadi belum ada daftar rujukan terverifikasi.
      </p>
    );
  }
  if (!refs.length) {
    return (
      <p className="text-xs text-rose-300">
        Tidak ditemukan hadits shahih/hasan atau ayat untuk episode ini, jadi semua adegan cerita ditandai perlu rujukan.
      </p>
    );
  }
  return (
    <div className="space-y-2">
      <p className="text-xs text-slate-400">
        Rujukan terverifikasi ({refs.length}). Teksnya diambil dari pustaka hadits, bukan ditulis AI. Kolom
        &quot;Rujukan&quot; di tiap adegan menunjuk ke kunci ini.
      </p>
      {refs.map((item) => (
        <RefCard key={item.key} item={item} />
      ))}
    </div>
  );
}
