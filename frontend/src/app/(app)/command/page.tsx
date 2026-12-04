"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Bot,
  CalendarDays,
  CheckCircle2,
  CircleDollarSign,
  Command,
  FileSearch,
  Loader2,
  Send,
  Sparkles,
  Workflow,
} from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";

import { useBusiness, useToast } from "@/components/providers";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  PageHeader,
  StatusBadge,
  Textarea,
} from "@/components/ui";
import { get, post } from "@/lib/api";
import type { Task } from "@/lib/types";
import { apiErrorMessage, timeAgo } from "@/lib/utils";

type CommandResult = {
  command_id: string;
  interpreted_type: string;
  task_ids: string[];
  workflow_run_id: string | null;
  status: string;
  summary: string;
  business_id: string | null;
};

type HistoryEntry = CommandResult & { prompt: string; at: string };

const promptGroups = [
  {
    label: "Reports",
    icon: CircleDollarSign,
    prompts: [
      "Give me an executive report",
      "Review this month's revenue and expenses",
      "How profitable are we right now?",
    ],
  },
  {
    label: "Research",
    icon: FileSearch,
    prompts: [
      "Research the AI productivity niche",
      "Analyze my top competitors",
      "Find affiliate opportunities in my niche",
    ],
  },
  {
    label: "Content",
    icon: CalendarDays,
    prompts: [
      "Prepare 5 YouTube ideas about AI workflows",
      "Create a content calendar for next month",
      "Draft a video script for my best topic",
    ],
  },
  {
    label: "Operations",
    icon: Workflow,
    prompts: [
      "Run the weekly executive report workflow",
      "Launch a new business in the finance niche",
      "What should we prioritize this week?",
    ],
  },
];

export default function CommandPage() {
  const { business, businessId } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [prompt, setPrompt] = useState("");
  const [autoExecute, setAutoExecute] = useState(true);
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const textarea = useRef<HTMLTextAreaElement>(null);

  const recentTasks = useQuery({
    queryKey: ["tasks", businessId, "command-recent"],
    queryFn: () => get<Task[]>(`/businesses/${businessId}/tasks?limit=8`),
    enabled: Boolean(businessId),
  });

  const run = useMutation({
    mutationFn: (command: string) =>
      post<CommandResult>("/command", {
        command,
        business_id: businessId,
        auto_execute: autoExecute,
      }),
    onSuccess: async (result, command) => {
      setHistory((current) => [
        { ...result, prompt: command, at: new Date().toISOString() },
        ...current,
      ]);
      setPrompt("");
      toast({
        title: result.status === "completed" ? "Command executed" : "Command queued",
        description: result.summary,
        tone: result.status === "completed" ? "success" : "info",
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["tasks", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard", businessId] }),
        queryClient.invalidateQueries({ queryKey: ["approvals"] }),
      ]);
    },
    onError: (error) =>
      toast({ title: "Command failed", description: apiErrorMessage(error), tone: "error" }),
  });

  function submit() {
    const trimmed = prompt.trim();
    if (trimmed.length < 3) return;
    run.mutate(trimmed);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Natural language operations"
        title="Command center"
        description={
          business
            ? `Delegate work to the ${business.name} workforce. High-risk actions still pause for your approval.`
            : "Create a business to start delegating work."
        }
        actions={
          <Badge tone={autoExecute ? "accent" : "neutral"}>
            <Sparkles className="size-3" /> {autoExecute ? "Auto-execute on" : "Plan only"}
          </Badge>
        }
      />

      <div className="grid gap-4 xl:grid-cols-[1.35fr_0.65fr]">
        <Card className="overflow-hidden">
          <div className="border-b border-white/8 bg-gradient-to-r from-teal-300/[0.06] to-transparent px-5 py-4">
            <div className="flex items-center gap-3">
              <span className="flex size-9 items-center justify-center rounded-xl bg-teal-300 text-slate-950">
                <Command className="size-4" />
              </span>
              <div>
                <p className="text-sm font-semibold text-white">COO console</p>
                <p className="text-[11px] text-slate-500">
                  Routed deterministically when possible; AI classification only when configured.
                </p>
              </div>
            </div>
          </div>

          <div className="p-5">
            <Textarea
              ref={textarea}
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              onKeyDown={(event) => {
                if ((event.metaKey || event.ctrlKey) && event.key === "Enter") submit();
              }}
              placeholder={
                business
                  ? "What should your AI workforce do next? Be specific about the outcome you want."
                  : "Launch a new business in the AI education niche…"
              }
              className="min-h-36 resize-none border-white/12 bg-black/30 text-sm leading-relaxed"
            />
            <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
              <label className="flex cursor-pointer items-center gap-2 text-[11px] text-slate-400">
                <input
                  type="checkbox"
                  checked={autoExecute}
                  onChange={(event) => setAutoExecute(event.target.checked)}
                  className="size-3.5 accent-teal-300"
                />
                Execute immediately when deterministic
              </label>
              <div className="flex items-center gap-2">
                <span className="hidden text-[10px] text-slate-600 sm:block">⌘ / Ctrl + Enter</span>
                <Button onClick={submit} loading={run.isPending} disabled={prompt.trim().length < 3}>
                  <Send className="size-4" /> Send command
                </Button>
              </div>
            </div>
          </div>

          <div className="border-t border-white/8 p-5">
            {history.length === 0 ? (
              <div className="rounded-xl border border-dashed border-white/10 p-8 text-center">
                <Bot className="mx-auto size-6 text-slate-500" />
                <p className="mt-3 text-xs font-medium text-slate-300">The console is ready</p>
                <p className="mt-1 text-[11px] text-slate-500">
                  Try an executive report — it runs from recorded data without an AI provider.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {history.map((entry) => (
                  <div
                    key={entry.command_id}
                    className="animate-in rounded-xl border border-white/8 bg-black/20 p-4"
                  >
                    <div className="flex items-start gap-3">
                      <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-md bg-teal-300/10 text-teal-300">
                        <CheckCircle2 className="size-3.5" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="text-xs font-medium text-slate-200">“{entry.prompt}”</p>
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <Badge tone="accent">{entry.interpreted_type.replace(/_/g, " ")}</Badge>
                          <StatusBadge status={entry.status} />
                          <span className="text-[10px] text-slate-500">{timeAgo(entry.at)}</span>
                        </div>
                        <p className="mt-2 whitespace-pre-wrap text-[11px] leading-relaxed text-slate-300">
                          {entry.summary}
                        </p>
                        <div className="mt-3 flex flex-wrap gap-3 text-[10px]">
                          {entry.task_ids.length > 0 ? (
                            <Link href="/tasks" className="flex items-center gap-1 text-teal-300">
                              {entry.task_ids.length} task{entry.task_ids.length > 1 ? "s" : ""} created{" "}
                              <ArrowRight className="size-3" />
                            </Link>
                          ) : null}
                          {entry.workflow_run_id ? (
                            <Link href="/tasks" className="flex items-center gap-1 text-sky-300">
                              Workflow run started <ArrowRight className="size-3" />
                            </Link>
                          ) : null}
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader
              title="Suggested commands"
              description="Deterministic routes work without external AI keys."
            />
            <div className="space-y-4 p-5 pt-3">
              {promptGroups.map((group) => (
                <div key={group.label}>
                  <p className="mb-1.5 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">
                    <group.icon className="size-3" /> {group.label}
                  </p>
                  <div className="space-y-1">
                    {group.prompts.map((item) => (
                      <button
                        key={item}
                        type="button"
                        onClick={() => {
                          setPrompt(item);
                          textarea.current?.focus();
                        }}
                        className="w-full rounded-md px-2 py-1.5 text-left text-[11px] leading-relaxed text-slate-400 transition hover:bg-white/5 hover:text-teal-200"
                      >
                        {item}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Recent tasks"
              description="The execution trail from this business."
              action={
                <Link href="/tasks" className="text-[11px] text-teal-300">
                  All
                </Link>
              }
            />
            <div className="p-4 pt-2">
              {recentTasks.isPending ? (
                <div className="flex items-center justify-center gap-2 py-6 text-xs text-slate-500">
                  <Loader2 className="size-3.5 animate-spin" /> Loading
                </div>
              ) : (recentTasks.data ?? []).length === 0 ? (
                <EmptyState title="No tasks yet" description="Your first command will appear here." />
              ) : (
                <div className="space-y-1">
                  {recentTasks.data!.map((task) => (
                    <div
                      key={task.id}
                      className="flex items-center gap-2 rounded-md px-2 py-2 hover:bg-white/[0.03]"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[11px] text-slate-300">{task.title}</p>
                        <p className="text-[9px] text-slate-600">
                          {task.task_type.replace(/_/g, " ")} · {timeAgo(task.created_at)}
                        </p>
                      </div>
                      <StatusBadge status={task.status} />
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
