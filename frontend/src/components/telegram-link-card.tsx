"use client";

// Links the owner's Telegram chat so the daily Film Sirah reminders reach them.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Send } from "lucide-react";

import { useToast } from "@/components/providers";
import { Button, Card, CardHeader } from "@/components/ui";
import { get, post } from "@/lib/api";
import { apiErrorMessage } from "@/lib/utils";

type TelegramStatus = { enabled: boolean; linked: boolean };
type TelegramLink = { code: string; deep_link: string | null; expires_at: string };

export function TelegramLinkCard() {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const status = useQuery({
    queryKey: ["telegram-status"],
    queryFn: () => get<TelegramStatus>("/films/telegram/status"),
    refetchInterval: (query) => (query.state.data?.enabled && !query.state.data.linked ? 10000 : false),
  });
  const link = useMutation({
    mutationFn: () => post<TelegramLink>("/films/telegram/link"),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["telegram-status"] }),
    onError: (error) => toast({ title: "Gagal membuat kode", description: apiErrorMessage(error), tone: "error" }),
  });

  const data = status.data;
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <Send className="size-4" /> Telegram (pengingat Film Sirah)
          </span>
        }
        description="Pengingat jatah klip harian dikirim ke Telegram pukul 07.00 dan 16.00 WIB."
      />
      <div className="space-y-3 p-5 text-xs text-slate-300">
        {status.isPending ? <p className="text-slate-500">Memeriksa status…</p> : null}
        {status.isError ? <p className="text-rose-300">{apiErrorMessage(status.error)}</p> : null}
        {data && !data.enabled ? (
          <p className="text-amber-300">Bot Telegram belum diatur di server (TELEGRAM_BOT_TOKEN).</p>
        ) : null}
        {data?.enabled && data.linked ? <p className="text-emerald-300">Telegram sudah terhubung.</p> : null}
        {data?.enabled ? (
          <>
            <Button
              size="sm"
              variant={data.linked ? "ghost" : "primary"}
              loading={link.isPending}
              onClick={() => link.mutate()}
            >
              Hubungkan Telegram
            </Button>
            {link.data ? (
              <div className="space-y-1.5 rounded-lg border border-white/8 p-3">
                <p>
                  Kode: <span className="font-mono text-sm text-teal-200">{link.data.code}</span>
                </p>
                <p>
                  Kirim <span className="font-mono text-teal-200">/start {link.data.code}</span> ke bot
                </p>
                {link.data.deep_link ? (
                  <a href={link.data.deep_link} target="_blank" rel="noreferrer" className="text-teal-300 underline">
                    Buka bot di Telegram
                  </a>
                ) : null}
              </div>
            ) : null}
          </>
        ) : null}
      </div>
    </Card>
  );
}
