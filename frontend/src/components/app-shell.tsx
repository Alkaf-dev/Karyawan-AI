"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Bell,
  Bot,
  BriefcaseBusiness,
  Building2,
  Clapperboard,
  CheckSquare,
  ChevronDown,
  Command,
  CreditCard,
  DollarSign,
  FileSearch,
  LayoutDashboard,
  LogOut,
  Menu,
  PenTool,
  Settings,
  Share2,
  ShieldCheck,
  Sparkles,
  Workflow,
  X,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { useAuth, useBusiness } from "@/components/providers";
import { Badge, Select } from "@/components/ui";
import { get, post } from "@/lib/api";
import type { Notification } from "@/lib/types";
import { cn, initials, timeAgo } from "@/lib/utils";

type NavItem = { href: string; label: string; icon: LucideIcon; badge?: "approvals" };

const navGroups: { label: string; items: NavItem[] }[] = [
  {
    label: "Command",
    items: [
      { href: "/", label: "Overview", icon: LayoutDashboard },
      { href: "/command", label: "Command Center", icon: Command },
      { href: "/office", label: "AI Business City", icon: Building2 },
      { href: "/businesses", label: "Businesses", icon: BriefcaseBusiness },
    ],
  },
  {
    label: "Workforce",
    items: [
      { href: "/agents", label: "AI Employees", icon: Bot },
      { href: "/tasks", label: "Tasks & Workflows", icon: CheckSquare },
      { href: "/approvals", label: "Approvals", icon: ShieldCheck, badge: "approvals" },
    ],
  },
  {
    label: "Growth engine",
    items: [
      { href: "/research", label: "Research", icon: FileSearch },
      { href: "/content", label: "Content Studio", icon: PenTool },
      { href: "/films", label: "Film Sirah", icon: Clapperboard },
      { href: "/social", label: "Social Channels", icon: Share2 },
      { href: "/monetization", label: "Revenue", icon: DollarSign },
    ],
  },
  {
    label: "System",
    items: [
      { href: "/billing", label: "Plan & Billing", icon: CreditCard },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

const titleMap: Record<string, string> = {
  "/": "Mission control",
  "/command": "Command center",
  "/office": "AI Business City",
  "/agents": "AI employees",
  "/tasks": "Tasks & workflows",
  "/approvals": "Approvals",
  "/research": "Research intelligence",
  "/content": "Content studio",
  "/films": "Film Sirah",
  "/social": "Social channels",
  "/monetization": "Revenue engine",
  "/settings": "Settings",
  "/settings/integrations": "Integrations",
  "/businesses": "Businesses",
};

function NotificationBell() {
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["notifications", "recent"],
    queryFn: () => get<Notification[]>("/notifications?limit=8"),
    refetchInterval: 60_000,
  });
  const unread = (query.data ?? []).filter((item) => !item.read_at).length;

  const markAll = useMutation({
    mutationFn: () => post<{ message: string }>("/notifications/read-all"),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
  });

  return (
    <div className="relative">
      <button
        type="button"
        aria-label="Notifications"
        onClick={() => setOpen((current) => !current)}
        className="relative flex size-9 items-center justify-center rounded-lg border border-white/10 bg-white/4 text-slate-300 transition hover:bg-white/8 hover:text-white"
      >
        <Bell className="size-4" />
        {unread > 0 ? (
          <span className="absolute -right-0.5 -top-0.5 flex size-4 items-center justify-center rounded-full bg-teal-300 text-[9px] font-bold text-slate-950">
            {unread > 9 ? "9+" : unread}
          </span>
        ) : null}
      </button>
      {open ? (
        <>
          <button
            type="button"
            aria-label="Close notifications"
            className="fixed inset-0 z-30 cursor-default"
            onClick={() => setOpen(false)}
          />
          <div className="panel absolute right-0 z-40 mt-2 w-[min(92vw,380px)] overflow-hidden rounded-xl">
            <div className="flex items-center justify-between border-b border-white/8 px-4 py-3">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-300">
                Notifications
              </p>
              <button
                type="button"
                disabled={!unread || markAll.isPending}
                onClick={() => markAll.mutate()}
                className="text-[11px] text-teal-300 disabled:opacity-40"
              >
                Mark all read
              </button>
            </div>
            <div className="max-h-80 overflow-y-auto">
              {query.isPending ? (
                <p className="px-4 py-6 text-center text-xs text-slate-500">Loading…</p>
              ) : (query.data ?? []).length === 0 ? (
                <p className="px-4 py-6 text-center text-xs text-slate-500">
                  No notifications yet. Agents will report here.
                </p>
              ) : (
                (query.data ?? []).map((item) => (
                  <div
                    key={item.id}
                    className={cn(
                      "border-b border-white/5 px-4 py-3",
                      !item.read_at && "bg-teal-300/[0.03]",
                    )}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <p className="text-xs font-medium text-white">{item.title}</p>
                      <span className="shrink-0 text-[10px] text-slate-500">{timeAgo(item.created_at)}</span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-slate-400">
                      {item.message}
                    </p>
                  </div>
                ))
              )}
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const { businesses, business, businessId, selectBusiness } = useBusiness();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);

  const closeOverlays = () => {
    setMobileOpen(false);
    setProfileOpen(false);
  };

  const approvals = useQuery({
    queryKey: ["approvals", "pending-count", businessId],
    queryFn: () => get<{ id: string }[]>(`/businesses/${businessId}/approvals?status_filter=pending`),
    enabled: Boolean(businessId),
  });
  const pendingApprovals = approvals.data?.length ?? 0;

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center justify-between border-b border-white/8 px-5">
        <Link href="/" className="flex items-center gap-3" onClick={closeOverlays}>
          <span className="relative flex size-8 items-center justify-center rounded-lg bg-teal-300 text-sm font-black text-slate-950">
            K
            <span className="absolute -right-1 -top-1 size-2 rounded-full bg-lime-300" />
          </span>
          <span>
            <span className="block text-sm font-semibold tracking-wide text-white">KARYAWAN</span>
            <span className="block text-[9px] uppercase tracking-[0.28em] text-teal-300/70">
              autonomous os
            </span>
          </span>
        </Link>
        <button
          type="button"
          className="lg:hidden"
          onClick={() => setMobileOpen(false)}
          aria-label="Close menu"
        >
          <X className="size-5 text-slate-400" />
        </button>
      </div>

      <div className="px-4 pb-4 pt-5">
        <p className="mb-2 px-1 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">
          Active business
        </p>
        <div className="relative">
          <Select
            aria-label="Active business"
            value={businessId ?? ""}
            onChange={(event) => selectBusiness(event.target.value)}
            disabled={!businesses.length}
            className="h-11 border-white/10 bg-white/[0.04] pr-9 text-xs"
          >
            {businesses.length ? null : <option value="">No businesses yet</option>}
            {businesses.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
          <ChevronDown className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
        </div>
        {business ? (
          <div className="mt-2 flex items-center gap-2 px-1">
            <span className="size-1.5 rounded-full bg-teal-300" />
            <span className="text-[10px] capitalize text-slate-500">{business.status}</span>
            <span className="text-[10px] text-slate-600">·</span>
            <span className="truncate text-[10px] text-slate-500">{business.niche || "General"}</span>
          </div>
        ) : (
          <Link href="/businesses" className="mt-2 block px-1 text-[11px] text-teal-300">
            Create your first business →
          </Link>
        )}
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-6">
        {navGroups.map((group) => (
          <div key={group.label}>
            <p className="mb-1 px-3 text-[9px] font-semibold uppercase tracking-[0.22em] text-slate-600">
              {group.label}
            </p>
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const active =
                  item.href === "/"
                    ? pathname === "/"
                    : pathname === item.href || pathname.startsWith(`${item.href}/`);
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={closeOverlays}
                    className={cn(
                      "group flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] transition",
                      active
                        ? "bg-teal-300/[0.09] text-teal-100"
                        : "text-slate-400 hover:bg-white/[0.04] hover:text-white",
                    )}
                  >
                    <Icon
                      className={cn(
                        "size-4 shrink-0",
                        active ? "text-teal-300" : "text-slate-500 group-hover:text-slate-300",
                      )}
                    />
                    <span className="flex-1">{item.label}</span>
                    {item.badge === "approvals" && pendingApprovals > 0 ? (
                      <span className="rounded bg-amber-300/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">
                        {pendingApprovals}
                      </span>
                    ) : null}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="border-t border-white/8 p-4">
        <div className="flex items-center gap-2 rounded-lg border border-white/8 bg-white/[0.03] px-3 py-2">
          <span className="live-dot size-2 rounded-full bg-teal-300" />
          <div className="min-w-0 flex-1">
            <p className="text-[11px] font-medium text-slate-200">Autonomous workforce</p>
            <p className="text-[10px] text-slate-500">Approvals stay human-controlled</p>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-white/8 bg-[#080d10]/95 backdrop-blur-xl lg:block">
        {sidebar}
      </aside>

      {mobileOpen ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            type="button"
            aria-label="Close menu"
            className="absolute inset-0 bg-black/70 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-72 border-r border-white/10 bg-[#080d10]">
            {sidebar}
          </aside>
        </div>
      ) : null}

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-white/8 bg-[#070b0e]/80 px-4 backdrop-blur-xl sm:px-6">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            aria-label="Open menu"
            className="flex size-9 items-center justify-center rounded-lg border border-white/10 text-slate-300 lg:hidden"
          >
            <Menu className="size-4" />
          </button>

          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-white">
              {titleMap[pathname] ?? "Command center"}
            </p>
            <p className="hidden text-[10px] text-slate-500 sm:block">
              {business ? `${business.name} · ${business.timezone}` : "No business selected"}
            </p>
          </div>

          {businesses.length > 1 ? (
            <div className="relative hidden md:block">
              <Select
                aria-label="Switch business"
                value={businessId ?? ""}
                onChange={(event) => selectBusiness(event.target.value)}
                className="h-9 w-44 border-white/10 bg-white/[0.03] pr-8 text-xs"
              >
                {businesses.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </Select>
              <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 size-3.5 -translate-y-1/2 text-slate-500" />
            </div>
          ) : null}

          <Link
            href="/command"
            className="hidden h-9 items-center gap-2 rounded-lg border border-teal-300/25 bg-teal-300/[0.06] px-3 text-xs text-teal-200 transition hover:bg-teal-300/10 sm:flex"
          >
            <Sparkles className="size-3.5" />
            Ask your COO
          </Link>

          <NotificationBell />

          <div className="relative">
            <button
              type="button"
              onClick={() => setProfileOpen((current) => !current)}
              className="flex size-9 items-center justify-center rounded-full border border-white/12 bg-white/6 text-[11px] font-semibold text-teal-100"
              aria-label="Account menu"
            >
              {initials(user?.full_name || user?.email || "K")}
            </button>
            {profileOpen ? (
              <>
                <button
                  type="button"
                  aria-label="Close account menu"
                  className="fixed inset-0 z-30 cursor-default"
                  onClick={() => setProfileOpen(false)}
                />
                <div className="panel absolute right-0 z-40 mt-2 w-56 rounded-xl p-2">
                  <div className="border-b border-white/8 px-3 py-2.5">
                    <p className="truncate text-xs font-medium text-white">
                      {user?.full_name || "Owner"}
                    </p>
                    <p className="truncate text-[11px] text-slate-500">{user?.email}</p>
                    <div className="mt-2 flex flex-wrap gap-1">
                      {user?.is_superuser ? <Badge tone="accent">Superuser</Badge> : null}
                      {user?.roles?.slice(0, 2).map((role) => (
                        <Badge key={role.id}>{role.name}</Badge>
                      ))}
                    </div>
                  </div>
                  <Link
                    href="/settings"
                    onClick={closeOverlays}
                    className="mt-1 flex items-center gap-2 rounded-md px-3 py-2 text-xs text-slate-300 hover:bg-white/6"
                  >
                    <Settings className="size-3.5" /> Account & system
                  </Link>
                  <button
                    type="button"
                    onClick={logout}
                    className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-xs text-rose-300 hover:bg-rose-400/10"
                  >
                    <LogOut className="size-3.5" /> Sign out
                  </button>
                </div>
              </>
            ) : null}
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1500px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          {children}
        </main>

        <footer className="mx-auto flex w-full max-w-[1500px] flex-wrap items-center justify-between gap-2 px-4 pb-8 pt-2 text-[10px] text-slate-600 sm:px-6 lg:px-8">
          <span className="flex items-center gap-2">
            <Activity className="size-3" /> Karyawan AI · human-supervised autonomy
          </span>
          <span className="flex items-center gap-2">
            <Workflow className="size-3" /> Revenue is only reported from recorded data
          </span>
        </footer>
      </div>
    </div>
  );
}
