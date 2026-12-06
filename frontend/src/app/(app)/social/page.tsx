"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  Check,
  ExternalLink,
  Link2,
  Plus,
  RefreshCw,
  Send,
  Share2,
  Unplug,
  Users,
} from "lucide-react";
import { useMemo, useState } from "react";

import { AutoPublishCard } from "@/components/auto-publish-card";
import { useBusiness, useToast } from "@/components/providers";
import {
  Badge,
  Button,
  Card,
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
import { del, get, post } from "@/lib/api";
import type { Platform, SocialAccount, SocialPost } from "@/lib/types";
import { apiErrorMessage, formatDate, timeAgo } from "@/lib/utils";

type TabKey = "channels" | "posts" | "analytics";

type AnalyticsRow = {
  id: string;
  platform_key: string;
  period_date: string;
  followers: number;
  likes: number;
  comments: number;
  shares: number;
  views: number;
};

const capabilityTone = (value: string) =>
  value === "implemented" || value.startsWith("implemented_")
    ? "success"
    : value === "not_supported_by_meta_api" || value.startsWith("requires_")
      ? "warning"
      : "neutral";

export default function SocialPage() {
  const { businessId, business } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<TabKey>("channels");
  const [postOpen, setPostOpen] = useState(false);
  const [postForm, setPostForm] = useState({
    title: "",
    caption: "",
    hashtags: "",
    account_ids: [] as string[],
  });

  const platforms = useQuery({
    queryKey: ["social-platforms"],
    queryFn: () => get<Platform[]>("/social/platforms"),
  });
  const accounts = useQuery({
    queryKey: ["social-accounts", businessId],
    queryFn: () => get<SocialAccount[]>(`/businesses/${businessId}/social/accounts`),
    enabled: Boolean(businessId),
  });
  const posts = useQuery({
    queryKey: ["social-posts", businessId],
    queryFn: () => get<SocialPost[]>(`/businesses/${businessId}/social/posts`),
    enabled: Boolean(businessId),
  });
  const analytics = useQuery({
    queryKey: ["social-analytics", businessId],
    queryFn: () => get<AnalyticsRow[]>(`/businesses/${businessId}/social/analytics?days=90`),
    enabled: Boolean(businessId),
  });

  const connected = accounts.data ?? [];
  const activeAccounts = connected.filter((account) => account.status === "connected");
  const followers = connected.reduce((sum, account) => sum + account.followers, 0);
  const latestAnalytics = useMemo(() => {
    const seen = new Set<string>();
    return (analytics.data ?? []).filter((row) => {
      const key = `${row.platform_key}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }, [analytics.data]);

  const connect = useMutation({
    mutationFn: (platformKey: string) =>
      post<{ authorization_url: string }>(
        `/businesses/${businessId}/social/connect/${platformKey}`,
      ),
    onSuccess: (result) => {
      if (result.authorization_url) {
        window.location.href = result.authorization_url;
      }
    },
    onError: (error) =>
      toast({
        title: "OAuth not available",
        description: apiErrorMessage(error),
        tone: "error",
      }),
  });

  const syncOne = useMutation({
    mutationFn: (id: string) => post<unknown>(`/social/accounts/${id}/sync-analytics`),
    onSuccess: async () => {
      toast({ title: "Analytics synced", tone: "success" });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["social-accounts", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["social-analytics", businessId] }),
      ]);
    },
    onError: (error) =>
      toast({ title: "Sync failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const syncAll = useMutation({
    mutationFn: () => post<unknown>(`/businesses/${businessId}/social/sync-analytics`),
    onSuccess: async () => {
      toast({ title: "All accounts synced", tone: "success" });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["social-accounts", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["social-analytics", businessId] }),
      ]);
    },
    onError: (error) =>
      toast({ title: "Sync failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const disconnect = useMutation({
    mutationFn: (id: string) => del<unknown>(`/social/accounts/${id}`),
    onSuccess: async () => {
      toast({
        title: "Account disconnected",
        description: "Tokens were removed. Historical posts and metrics are retained.",
        tone: "success",
      });
      await queryClient.invalidateQueries({ queryKey: ["social-accounts", businessId] });
    },
    onError: (error) =>
      toast({ title: "Disconnect failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const createPost = useMutation({
    mutationFn: () =>
      post<SocialPost>(`/businesses/${businessId}/social/posts`, {
        title: postForm.title,
        caption: postForm.caption,
        hashtags: postForm.hashtags
          .split(/[\s,]+/)
          .map((item) => item.replace(/^#/, "").trim())
          .filter(Boolean),
        social_account_ids: postForm.account_ids,
      }),
    onSuccess: async () => {
      toast({ title: "Post drafted", tone: "success" });
      setPostOpen(false);
      setPostForm({ title: "", caption: "", hashtags: "", account_ids: [] });
      await queryClient.invalidateQueries({ queryKey: ["social-posts", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not create post", description: apiErrorMessage(error), tone: "error" }),
  });

  const publish = useMutation({
    mutationFn: (id: string) =>
      post<{ status: string; results: { status?: string; error?: string }[] }>(
        `/social/posts/${id}/publish`,
      ),
    onSuccess: async (result) => {
      toast({
        title:
          result.status === "awaiting_approval"
            ? "Publishing submitted for approval"
            : `Publishing ${result.status}`,
        description:
          result.status === "awaiting_approval"
            ? "Approve it in Approvals to release the post."
            : result.results.find((item) => item.error)?.error,
        tone: result.status === "awaiting_approval" ? "info" : "success",
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["social-posts", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["approvals"] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard", businessId] }),
      ]);
    },
    onError: (error) =>
      toast({ title: "Publishing failed", description: apiErrorMessage(error), tone: "error" }),
  });

  if (!businessId) {
    return (
      <Card>
        <EmptyState
          icon={<Share2 className="size-5" />}
          title="Select a business first"
          description="Social channels are connected per business."
        />
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Distribution"
        title="Social channels"
        description={`${business?.name ?? "This business"} publishes through real OAuth connections. Publishing always passes the approval gate.`}
        actions={
          <>
            <Button
              variant="secondary"
              onClick={() => syncAll.mutate()}
              loading={syncAll.isPending}
              disabled={activeAccounts.length === 0}
            >
              <RefreshCw className="size-4" /> Sync analytics
            </Button>
            <Button onClick={() => setPostOpen(true)} disabled={activeAccounts.length === 0}>
              <Plus className="size-4" /> New post
            </Button>
          </>
        }
      />

      <AutoPublishCard />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Connected accounts" value={activeAccounts.length} icon={<Link2 className="size-4" />} tone="accent" />
        <StatCard label="Followers" value={followers} icon={<Users className="size-4" />} />
        <StatCard label="Posts" value={posts.data?.length ?? "—"} icon={<Send className="size-4" />} />
        <StatCard
          label="Latest snapshots"
          value={latestAnalytics.length}
          hint="Only from recorded platform analytics"
          icon={<BarChart3 className="size-4" />}
        />
      </div>

      <Tabs
        tabs={[
          { value: "channels", label: "Channels", count: connected.length },
          { value: "posts", label: "Posts", count: posts.data?.length },
          { value: "analytics", label: "Analytics" },
        ]}
        value={tab}
        onChange={(value) => setTab(value as TabKey)}
      />

      {tab === "channels" ? (
        <div className="space-y-4">
          <Card>
            <div className="border-b border-white/8 px-5 py-3">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-300">
                Platform capability matrix
              </p>
              <p className="mt-1 text-[10px] text-slate-500">
                Statuses mirror the backend registry. Unsupported capabilities are reported honestly.
              </p>
            </div>
            <div className="grid gap-2 p-4 md:grid-cols-2 xl:grid-cols-3">
              {(platforms.data ?? []).map((platform) => {
                const account =
                  connected.find((item) => item.platform_key === platform.key && item.status === "connected") ??
                  connected.find((item) => item.platform_key === platform.key);
                const caps = Object.entries(platform.capabilities ?? {}).filter(
                  ([key]) => !["comments", "webhooks", "monetary_analytics"].includes(key),
                );
                return (
                  <div key={platform.key} className="rounded-xl border border-white/8 bg-white/[0.015] p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-xs font-semibold text-white">{platform.name}</p>
                        {account ? (
                          <p className="mt-0.5 text-[10px] text-slate-500">
                            {account.account_name || account.external_id}
                          </p>
                        ) : (
                          <p className="mt-0.5 text-[10px] text-slate-500">Not connected</p>
                        )}
                      </div>
                      {account ? <StatusBadge status={account.status} /> : <Badge>idle</Badge>}
                    </div>
                    <div className="mt-2.5 flex flex-wrap gap-1">
                      {caps.slice(0, 4).map(([key, value]) => (
                        <Badge key={key} tone={capabilityTone(String(value))}>
                          {key.replace(/_/g, " ")}
                        </Badge>
                      ))}
                    </div>
                    {platform.key === "youtube" ? (
                      <p className="mt-2.5 text-[10px] leading-relaxed text-slate-500">
                        Dengan menyambungkan YouTube, Anda setuju dengan{" "}
                        <a href="https://www.youtube.com/t/terms" target="_blank" rel="noreferrer" className="underline">
                          Persyaratan Layanan YouTube
                        </a>{" "}
                        dan{" "}
                        <a href="/privacy" className="underline">
                          Kebijakan Privasi
                        </a>{" "}
                        kami. Akses bisa dicabut kapan saja di{" "}
                        <a href="https://myaccount.google.com/permissions" target="_blank" rel="noreferrer" className="underline">
                          izin akun Google
                        </a>
                        .
                      </p>
                    ) : null}
                    <div className="mt-3 flex items-center justify-between">
                      <a
                        href={platform.docs_url}
                        target="_blank"
                        rel="noreferrer"
                        className="flex items-center gap-1 text-[10px] text-slate-500 hover:text-slate-300"
                      >
                        API docs <ExternalLink className="size-3" />
                      </a>
                      {account && account.status === "connected" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => syncOne.mutate(account.id)}
                          loading={syncOne.isPending && syncOne.variables === account.id}
                        >
                          <RefreshCw className="size-3" /> Sync
                        </Button>
                      ) : (
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => connect.mutate(platform.key)}
                          loading={connect.isPending && connect.variables === platform.key}
                        >
                          Connect
                        </Button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </Card>

          {connected.length > 0 ? (
            <Card>
              <div className="border-b border-white/8 px-5 py-3">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-300">
                  Connected accounts
                </p>
              </div>
              <div className="divide-y divide-white/5">
                {connected.map((account) => (
                  <div key={account.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                    <span className="flex size-8 items-center justify-center rounded-lg bg-white/5 text-teal-300">
                      <Link2 className="size-4" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-xs font-medium text-white">
                        {account.account_name || account.external_id || account.platform_key}
                      </p>
                      <p className="text-[10px] text-slate-500">
                        {account.platform_key} · {account.followers} followers ·{" "}
                        {account.last_synced_at ? `synced ${timeAgo(account.last_synced_at)}` : "never synced"}
                      </p>
                      {account.error_note ? (
                        <p className="mt-0.5 text-[10px] text-amber-200/80">{account.error_note}</p>
                      ) : null}
                    </div>
                    <StatusBadge status={account.status} />
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        if (window.confirm(`Disconnect ${account.platform_key}? History is retained.`)) {
                          disconnect.mutate(account.id);
                        }
                      }}
                    >
                      <Unplug className="size-3.5" /> Disconnect
                    </Button>
                  </div>
                ))}
              </div>
            </Card>
          ) : null}

          <p className="rounded-lg border border-white/8 bg-white/[0.02] p-3 text-[10px] leading-relaxed text-slate-500">
            Missing credentials? Add each platform&apos;s client id/secret as environment variables, then
            restart the API. OAuth callbacks return to the Integrations page.
          </p>
        </div>
      ) : null}

      {tab === "posts" ? (
        posts.isPending ? (
          <LoadingCard label="Loading posts" />
        ) : (posts.data ?? []).length === 0 ? (
          <Card>
            <EmptyState
              icon={<Send className="size-5" />}
              title="No posts"
              description="Draft a post and submit it for approval before publishing."
              action={
                <Button onClick={() => setPostOpen(true)} disabled={activeAccounts.length === 0}>
                  New post
                </Button>
              }
            />
          </Card>
        ) : (
          <div className="space-y-2">
            {(posts.data ?? []).map((item) => (
              <Card key={item.id} className="p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-xs font-semibold text-white">{item.title || "Untitled post"}</p>
                      <StatusBadge status={item.status} />
                      {item.scheduled_at ? (
                        <Badge tone="info">scheduled {formatDate(item.scheduled_at)}</Badge>
                      ) : null}
                    </div>
                    <p className="mt-1.5 whitespace-pre-wrap text-[11px] leading-relaxed text-slate-300">
                      {item.caption}
                    </p>
                    {item.hashtags.length ? (
                      <p className="mt-1 text-[10px] text-teal-300/70">
                        {item.hashtags.map((tag) => `#${String(tag).replace(/^#/, "")}`).join(" ")}
                      </p>
                    ) : null}
                    <p className="mt-1.5 text-[10px] text-slate-500">
                      Drafted {timeAgo(item.created_at)}
                      {item.media_urls.length ? ` · ${item.media_urls.length} media` : ""}
                    </p>
                  </div>
                  {["draft", "failed"].includes(item.status) ? (
                    <Button
                      size="sm"
                      onClick={() => publish.mutate(item.id)}
                      loading={publish.isPending && publish.variables === item.id}
                    >
                      <Send className="size-3.5" /> Request publish
                    </Button>
                  ) : item.status === "awaiting_approval" ? (
                    <Badge tone="warning">
                      <Check className="size-3" /> Awaiting approval
                    </Badge>
                  ) : null}
                </div>
              </Card>
            ))}
          </div>
        )
      ) : null}

      {tab === "analytics" ? (
        latestAnalytics.length === 0 ? (
          <Card>
            <EmptyState
              icon={<BarChart3 className="size-5" />}
              title="No analytics captured"
              description="Connect an account and sync analytics. Numbers are never estimated."
              action={
                activeAccounts.length ? (
                  <Button size="sm" onClick={() => syncAll.mutate()} loading={syncAll.isPending}>
                    Sync now
                  </Button>
                ) : undefined
              }
            />
          </Card>
        ) : (
          <Card>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-xs">
                <thead>
                  <tr className="border-b border-white/8 text-[10px] uppercase tracking-[0.12em] text-slate-500">
                    <th className="px-5 py-3 font-medium">Platform</th>
                    <th className="px-3 py-3 font-medium">Captured</th>
                    <th className="px-3 py-3 text-right font-medium">Followers</th>
                    <th className="px-3 py-3 text-right font-medium">Views</th>
                    <th className="px-3 py-3 text-right font-medium">Likes</th>
                    <th className="px-3 py-3 text-right font-medium">Comments</th>
                    <th className="px-3 py-3 text-right font-medium">Shares</th>
                  </tr>
                </thead>
                <tbody>
                  {latestAnalytics.map((row) => (
                    <tr key={row.id} className="border-b border-white/5">
                      <td className="px-5 py-3 font-medium capitalize text-slate-200">{row.platform_key}</td>
                      <td className="px-3 py-3 text-slate-500">{formatDate(row.period_date)}</td>
                      <td className="px-3 py-3 text-right text-slate-300">{row.followers}</td>
                      <td className="px-3 py-3 text-right text-slate-300">{row.views}</td>
                      <td className="px-3 py-3 text-right text-slate-300">{row.likes}</td>
                      <td className="px-3 py-3 text-right text-slate-300">{row.comments}</td>
                      <td className="px-3 py-3 text-right text-slate-300">{row.shares}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )
      ) : null}

      <Modal
        open={postOpen}
        onClose={() => setPostOpen(false)}
        title="Draft a social post"
        description="Publishing creates an approval request. Nothing is sent until it is approved."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setPostOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => createPost.mutate()}
              loading={createPost.isPending}
              disabled={postForm.caption.trim().length === 0 || postForm.account_ids.length === 0}
            >
              Save draft
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Title" hint="Internal label; not necessarily published.">
            <Input
              value={postForm.title}
              onChange={(event) => setPostForm({ ...postForm, title: event.target.value })}
              placeholder="Launch teaser"
            />
          </Field>
          <Field label="Caption">
            <Textarea
              value={postForm.caption}
              onChange={(event) => setPostForm({ ...postForm, caption: event.target.value })}
              className="min-h-28"
              placeholder="The exact copy to publish…"
            />
          </Field>
          <Field label="Hashtags" hint="Space or comma separated. # is optional.">
            <Input
              value={postForm.hashtags}
              onChange={(event) => setPostForm({ ...postForm, hashtags: event.target.value })}
              placeholder="AI, productivity, workflows"
            />
          </Field>
          <Field label="Publish to" hint="Only connected accounts appear here.">
            <Select
              value=""
              onChange={(event) => {
                const id = event.target.value;
                if (id && !postForm.account_ids.includes(id)) {
                  setPostForm({ ...postForm, account_ids: [...postForm.account_ids, id] });
                }
              }}
            >
              <option value="">Add an account…</option>
              {activeAccounts.map((account) => (
                <option key={account.id} value={account.id}>
                  {account.platform_key} · {account.account_name || account.external_id}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex flex-wrap gap-1.5">
            {postForm.account_ids.map((id) => {
              const account = connected.find((item) => item.id === id);
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() =>
                    setPostForm({
                      ...postForm,
                      account_ids: postForm.account_ids.filter((item) => item !== id),
                    })
                  }
                  className="rounded-md border border-teal-300/25 bg-teal-300/10 px-2 py-1 text-[10px] text-teal-200"
                >
                  {account?.account_name || account?.platform_key || id} ×
                </button>
              );
            })}
          </div>
        </div>
      </Modal>
    </div>
  );
}
