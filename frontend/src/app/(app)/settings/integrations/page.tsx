"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  FlaskConical,
  KeyRound,
  Plug,
  RefreshCw,
  Share2,
  ShieldCheck,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { useAuth, useBusiness, useToast } from "@/components/providers";
import { TelegramLinkCard } from "@/components/telegram-link-card";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  StatCard,
  StatusBadge,
} from "@/components/ui";
import { del, get, post, put } from "@/lib/api";
import type {
  AIProviderStatus,
  Integration,
  SocialAccount,
  SpeechCapabilities,
} from "@/lib/types";
import { apiErrorMessage, timeAgo } from "@/lib/utils";

type ProviderUsage = {
  month: string;
  total_estimated_cost_usd: string;
  by_model: {
    provider: string;
    model: string;
    requests: number;
    input_tokens: number;
    output_tokens: number;
    cost_usd: string;
  }[];
};

function IntegrationsContent() {
  const { user } = useAuth();
  const { businessId } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const searchParams = useSearchParams();
  const [keyProvider, setKeyProvider] = useState<AIProviderStatus | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [dismissedCallback, setDismissedCallback] = useState(false);
  const announced = useRef(false);

  const callbackStatus = searchParams.get("status");
  const callbackPlatform = searchParams.get("platform") ?? "platform";
  const callbackMessage = searchParams.get("message") ?? "";
  const callback =
    callbackStatus && !dismissedCallback
      ? { status: callbackStatus, platform: callbackPlatform, message: callbackMessage }
      : null;

  const providers = useQuery({
    queryKey: ["ai-provider-status"],
    queryFn: () => get<AIProviderStatus[]>("/ai/providers/status"),
  });
  const integrations = useQuery({
    queryKey: ["integrations"],
    queryFn: () => get<Integration[]>("/integrations"),
  });
  const accounts = useQuery({
    queryKey: ["social-accounts", businessId],
    queryFn: () => get<SocialAccount[]>(`/businesses/${businessId}/social/accounts`),
    enabled: Boolean(businessId),
  });
  const media = useQuery({
    queryKey: ["media-capabilities"],
    queryFn: () => get<SpeechCapabilities>("/media/capabilities"),
  });
  const usage = useQuery({
    queryKey: ["ai-usage-summary", businessId],
    queryFn: () => get<ProviderUsage>(`/businesses/${businessId}/ai/usage/summary`),
    enabled: Boolean(businessId),
  });

  useEffect(() => {
    if (!callbackStatus || announced.current) return;
    announced.current = true;
    toast({
      title:
        callbackStatus === "connected"
          ? `${callbackPlatform} connected`
          : `${callbackPlatform} connection failed`,
      description:
        callbackStatus === "connected"
          ? "The account is now available for publishing."
          : callbackMessage,
      tone: callbackStatus === "connected" ? "success" : "error",
    });
  }, [callbackStatus, callbackPlatform, callbackMessage, toast]);

  const saveKey = useMutation({
    mutationFn: () =>
      put<{ configured: boolean }>(`/ai/providers/${keyProvider!.key}/key`, { api_key: apiKey }),
    onSuccess: async () => {
      toast({
        title: "API key stored",
        description: "The key is encrypted at rest. Test connectivity before relying on it.",
        tone: "success",
      });
      setKeyProvider(null);
      setApiKey("");
      await queryClient.invalidateQueries({ queryKey: ["ai-provider-status"] });
    },
    onError: (error) =>
      toast({ title: "Could not save key", description: apiErrorMessage(error), tone: "error" }),
  });

  const clearKey = useMutation({
    mutationFn: (key: string) => del<unknown>(`/ai/providers/${key}/key`),
    onSuccess: async () => {
      toast({ title: "Stored key removed", tone: "info" });
      await queryClient.invalidateQueries({ queryKey: ["ai-provider-status"] });
    },
    onError: (error) =>
      toast({ title: "Could not clear key", description: apiErrorMessage(error), tone: "error" }),
  });

  const testProvider = useMutation({
    mutationFn: (provider: AIProviderStatus) =>
      post<{ response: string; model: string }>("/ai/providers/test", {
        provider: provider.key,
      }),
    onSuccess: (result) => {
      toast({
        title: "Provider reachable",
        description: `${result.model}: ${result.response.slice(0, 120)}`,
        tone: "success",
      });
    },
    onError: (error) =>
      toast({ title: "Provider test failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const checkIntegration = useMutation({
    mutationFn: (key: string) => post<{ status: string }>(`/integrations/${key}/check`),
    onSuccess: async () => {
      toast({ title: "Integration checked", tone: "success" });
      await queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
    onError: (error) =>
      toast({ title: "Check failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const connected = (accounts.data ?? []).filter((account) => account.status === "connected");
  const configuredProviders = (providers.data ?? []).filter((provider) => provider.configured);

  const grouped = (integrations.data ?? []).reduce<Record<string, Integration[]>>((acc, item) => {
    const category = item.category || "other";
    acc[category] = [...(acc[category] ?? []), item];
    return acc;
  }, {});

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="System connections"
        title="Integrations"
        description="Provider keys, OAuth channels, and capability status. Secrets are encrypted at rest; environment keys remain the recommended production path."
        actions={
          <Link
            href="/social"
            className="flex h-10 items-center gap-2 rounded-lg border border-white/10 bg-white/5 px-4 text-xs text-slate-200 hover:bg-white/10"
          >
            <Share2 className="size-4" /> Social channels
          </Link>
        }
      />

      <TelegramLinkCard />

      {callback ? (
        <div
          className={`flex items-start gap-2 rounded-xl border p-3 text-[11px] ${
            callback.status === "connected"
              ? "border-emerald-400/25 bg-emerald-400/5 text-emerald-200"
              : "border-rose-400/25 bg-rose-400/5 text-rose-200"
          }`}
        >
          {callback.status === "connected" ? (
            <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
          ) : (
            <XCircle className="mt-0.5 size-4 shrink-0" />
          )}
          <span className="flex-1">
            {callback.status === "connected"
              ? `${callback.platform} OAuth completed successfully.`
              : `${callback.platform} OAuth failed${callback.message ? `: ${callback.message}` : "."}`}
          </span>
          <button
            type="button"
            aria-label="Dismiss OAuth result"
            onClick={() => setDismissedCallback(true)}
            className="text-current/70 transition hover:text-current"
          >
            <X className="size-3.5" />
          </button>
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Configured providers"
          value={`${configuredProviders.length}/${providers.data?.length ?? 0}`}
          icon={<Cpu className="size-4" />}
          tone={configuredProviders.length ? "accent" : "warning"}
        />
        <StatCard
          label="Connected channels"
          value={connected.length}
          icon={<Plug className="size-4" />}
        />
        <StatCard
          label="AI spend this month"
          value={`$${Number(usage.data?.total_estimated_cost_usd ?? 0).toFixed(4)}`}
          hint="Estimated from recorded usage"
          icon={<KeyRound className="size-4" />}
        />
        <StatCard
          label="Media toolchain"
          value={media.data?.ffmpeg_available ? "Ready" : "Missing FFmpeg"}
          hint={media.data?.ffmpeg_available ? "Video render available" : "Voice render is blocked"}
          icon={<FlaskConical className="size-4" />}
          tone={media.data?.ffmpeg_available ? "accent" : "warning"}
        />
      </div>

      <Card>
        <CardHeader
          title="AI providers"
          description="Priority order and configuration status. Keys are never returned by the API."
        />
        <div className="grid gap-2 p-5 pt-3 md:grid-cols-3">
          {providers.isPending ? (
            <p className="col-span-full text-[11px] text-slate-500">Loading providers…</p>
          ) : (
            (providers.data ?? []).map((provider) => (
              <div
                key={provider.key}
                className="rounded-xl border border-white/8 bg-white/[0.015] p-4"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="flex items-center gap-1.5 text-xs font-semibold text-white">
                      {provider.name}
                      {provider.is_default ? <Badge tone="accent">default</Badge> : null}
                    </p>
                    <p className="mt-0.5 text-[10px] text-slate-500">
                      {provider.configured
                        ? provider.db_key_present
                          ? "key stored in encrypted DB"
                          : "key from environment"
                        : "no credentials"}
                    </p>
                  </div>
                  <Badge tone={provider.configured ? "success" : "warning"}>
                    {provider.configured ? "configured" : "awaiting key"}
                  </Badge>
                </div>
                <div className="mt-3 flex flex-wrap gap-1.5 text-[9px] text-slate-500">
                  <span className="rounded bg-black/30 px-1.5 py-0.5">
                    env {provider.env_key_present ? "✓" : "—"}
                  </span>
                  <span className="rounded bg-black/30 px-1.5 py-0.5">
                    db {provider.db_key_present ? "✓" : "—"}
                  </span>
                  <span className="rounded bg-black/30 px-1.5 py-0.5">
                    {provider.enabled ? "enabled" : "disabled"}
                  </span>
                </div>
                {user?.is_superuser ? (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        setKeyProvider(provider);
                        setApiKey("");
                      }}
                    >
                      <KeyRound className="size-3" /> {provider.db_key_present ? "Replace" : "Add key"}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={!provider.configured}
                      loading={testProvider.isPending && testProvider.variables?.key === provider.key}
                      onClick={() => testProvider.mutate(provider)}
                    >
                      <RefreshCw className="size-3" /> Test
                    </Button>
                    {provider.db_key_present ? (
                      <Button
                        size="icon"
                        variant="ghost"
                        aria-label="Clear stored key"
                        onClick={() => {
                          if (window.confirm(`Remove the stored ${provider.name} key?`)) {
                            clearKey.mutate(provider.key);
                          }
                        }}
                      >
                        <Trash2 className="size-3.5 text-rose-300" />
                      </Button>
                    ) : null}
                  </div>
                ) : null}
              </div>
            ))
          )}
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-[1.1fr_0.9fr]">
        <Card>
          <CardHeader
            title="System integrations"
            description="Status is derived from environment variables and seeded capability metadata."
          />
          <div className="space-y-4 p-5 pt-3">
            {integrations.isPending ? (
              <p className="text-[11px] text-slate-500">Loading integrations…</p>
            ) : (
              Object.entries(grouped).map(([category, rows]) => (
                <div key={category}>
                  <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">
                    {category.replace(/_/g, " ")}
                  </p>
                  <div className="space-y-1.5">
                    {rows.map((integration) => (
                      <div
                        key={integration.id}
                        className="flex flex-wrap items-center gap-2 rounded-lg border border-white/8 bg-white/[0.015] px-3 py-2.5"
                      >
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-[11px] font-medium text-slate-200">
                            {integration.name}
                          </p>
                          <p className="truncate text-[10px] text-slate-500">
                            {integration.notes || integration.key}
                          </p>
                        </div>
                        <StatusBadge status={integration.status} />
                        {user?.is_superuser ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            loading={
                              checkIntegration.isPending && checkIntegration.variables === integration.key
                            }
                            onClick={() => checkIntegration.mutate(integration.key)}
                          >
                            Check
                          </Button>
                        ) : null}
                      </div>
                    ))}
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader
              title="Connected social accounts"
              description="OAuth tokens are encrypted; publishing requires approval."
              action={
                <Link href="/social" className="text-[11px] text-teal-300">
                  Manage
                </Link>
              }
            />
            <div className="p-4 pt-2">
              {accounts.isPending ? (
                <p className="py-4 text-center text-[11px] text-slate-500">Loading…</p>
              ) : connected.length === 0 ? (
                <EmptyState
                  icon={<Share2 className="size-5" />}
                  title="No connected channels"
                  description="Connect a platform from the Social page. Callback returns here."
                />
              ) : (
                <div className="space-y-1.5">
                  {connected.map((account) => (
                    <div
                      key={account.id}
                      className="flex items-center gap-2 rounded-lg border border-white/8 px-3 py-2"
                    >
                      <span className="size-1.5 rounded-full bg-emerald-300" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[11px] text-slate-200">
                          {account.platform_key} · {account.account_name || account.external_id}
                        </p>
                        <p className="text-[10px] text-slate-500">
                          {account.followers} followers
                          {account.last_synced_at ? ` · synced ${timeAgo(account.last_synced_at)}` : ""}
                        </p>
                      </div>
                      <ShieldCheck className="size-3.5 text-teal-300" />
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader title="Media toolchain" description="Honest capability reporting." />
            <div className="space-y-2 p-5 pt-3 text-[11px]">
              <div className="flex items-center justify-between">
                <span className="text-slate-400">FFmpeg</span>
                <Badge tone={media.data?.ffmpeg_available ? "success" : "danger"}>
                  {media.data?.ffmpeg_available ? "installed" : "missing"}
                </Badge>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-400">FFprobe</span>
                <Badge tone={media.data?.ffprobe_available ? "success" : "danger"}>
                  {media.data?.ffprobe_available ? "installed" : "missing"}
                </Badge>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-400">Public media base</span>
                <span className="truncate font-mono text-[10px] text-slate-500">
                  {media.data?.public_media_base || "not set"}
                </span>
              </div>
              {(media.data?.notes ?? []).map((note) => (
                <p key={note} className="flex items-start gap-1.5 text-[10px] leading-relaxed text-amber-200/70">
                  <AlertTriangle className="mt-0.5 size-3 shrink-0" /> {note}
                </p>
              ))}
            </div>
          </Card>
        </div>
      </div>

      {usage.data?.by_model?.length ? (
        <Card>
          <CardHeader
            title={`AI usage · ${usage.data.month}`}
            description="Recorded provider calls. Cost is an estimate from the local reference table."
          />
          <div className="overflow-x-auto p-4 pt-2">
            <table className="w-full min-w-[600px] text-left text-xs">
              <thead>
                <tr className="border-b border-white/8 text-[10px] uppercase tracking-[0.12em] text-slate-500">
                  <th className="py-2.5 font-medium">Provider / model</th>
                  <th className="py-2.5 text-right font-medium">Requests</th>
                  <th className="py-2.5 text-right font-medium">Tokens in</th>
                  <th className="py-2.5 text-right font-medium">Tokens out</th>
                  <th className="py-2.5 text-right font-medium">Est. cost</th>
                </tr>
              </thead>
              <tbody>
                {usage.data.by_model.map((row) => (
                  <tr key={`${row.provider}-${row.model}`} className="border-b border-white/5">
                    <td className="py-2.5 text-slate-300">
                      {row.provider} · <span className="font-mono text-[10px]">{row.model}</span>
                    </td>
                    <td className="py-2.5 text-right text-slate-400">{row.requests}</td>
                    <td className="py-2.5 text-right text-slate-400">{row.input_tokens}</td>
                    <td className="py-2.5 text-right text-slate-400">{row.output_tokens}</td>
                    <td className="py-2.5 text-right font-mono text-[11px] text-teal-200">
                      ${Number(row.cost_usd).toFixed(4)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : null}

      <Modal
        open={Boolean(keyProvider)}
        onClose={() => setKeyProvider(null)}
        title={`Configure ${keyProvider?.name ?? "provider"}`}
        description="The key is encrypted with the application Fernet key before storage and never returned."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setKeyProvider(null)}>
              Cancel
            </Button>
            <Button
              onClick={() => saveKey.mutate()}
              loading={saveKey.isPending}
              disabled={apiKey.trim().length < 8}
            >
              <KeyRound className="size-4" /> Save encrypted key
            </Button>
          </div>
        }
      >
        <Field
          label="API key"
          hint="Prefer environment variables in production. Saving here overrides the env key."
        >
          <Input
            type="password"
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder="sk-…"
            autoComplete="off"
          />
        </Field>
      </Modal>
    </div>
  );
}

export default function IntegrationsPage() {
  return (
    <Suspense
      fallback={
        <div className="py-20 text-center text-xs text-slate-500">Loading integrations…</div>
      }
    >
      <IntegrationsContent />
    </Suspense>
  );
}
