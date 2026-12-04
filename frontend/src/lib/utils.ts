import { clsx, type ClassValue } from "clsx";
import { formatDistanceToNowStrict } from "date-fns";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatCurrency(value: string | number | null | undefined, currency = "USD") {
  const numeric = Number(value ?? 0);
  if (!Number.isFinite(numeric)) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(numeric);
}

export function formatCompact(value: string | number | null | undefined) {
  const numeric = Number(value ?? 0);
  if (!Number.isFinite(numeric)) return "—";
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(
    numeric,
  );
}

export function formatPercent(value: string | number | null | undefined) {
  const numeric = Number(value ?? 0);
  if (!Number.isFinite(numeric)) return "—";
  return `${numeric.toFixed(numeric % 1 === 0 ? 0 : 1)}%`;
}

export function formatDate(value: string | null | undefined) {
  if (!value) return "—";
  return new Date(value).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function formatDateTime(value: string | null | undefined) {
  if (!value) return "—";
  return new Date(value).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function timeAgo(value: string | null | undefined) {
  if (!value) return "never";
  try {
    return `${formatDistanceToNowStrict(new Date(value))} ago`;
  } catch {
    return "—";
  }
}

export function titleCase(value: string) {
  return value
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

export function currentMonth() {
  return new Date().toISOString().slice(0, 7);
}

export function statusTone(status: string): "success" | "warning" | "danger" | "info" | "neutral" {
  const normalized = status.toLowerCase();
  if (["completed", "published", "connected", "active", "approved", "actual", "paid"].includes(normalized)) {
    return "success";
  }
  if (
    ["awaiting_approval", "pending", "pending_approval", "scheduled", "queued", "estimated", "draft"].includes(
      normalized,
    )
  ) {
    return "warning";
  }
  if (["failed", "blocked", "rejected", "error", "qa_failed", "disconnected"].includes(normalized)) {
    return "danger";
  }
  if (["running", "assigned", "in_progress", "generating"].includes(normalized)) {
    return "info";
  }
  return "neutral";
}

export function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
}

export function apiErrorMessage(error: unknown) {
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}
