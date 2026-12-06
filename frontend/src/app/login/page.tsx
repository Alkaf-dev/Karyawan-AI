"use client";

import { ArrowRight, Bot, Command, LineChart, ShieldCheck, Sparkles } from "lucide-react";
import Link from "next/link";

import { LegalFooter } from "@/components/legal-footer";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/providers";
import { Button, Field, Input } from "@/components/ui";
import { apiErrorMessage } from "@/lib/utils";

export default function LoginPage() {
  const { user, loading, login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!loading && user) router.replace("/");
  }, [loading, user, router]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await login(email.trim(), password);
    } catch (caught) {
      setError(apiErrorMessage(caught));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="relative flex min-h-screen overflow-hidden">
      <div className="grid-noise pointer-events-none absolute inset-0 opacity-60" />

      <div className="relative hidden w-[56%] flex-col justify-between border-r border-white/8 p-10 lg:flex xl:p-14">
        <div className="flex items-center gap-3">
          <span className="flex size-9 items-center justify-center rounded-xl bg-teal-300 text-base font-black text-slate-950">
            K
          </span>
          <div>
            <p className="text-sm font-semibold tracking-[0.18em] text-white">KARYAWAN AI</p>
            <p className="text-[10px] uppercase tracking-[0.24em] text-teal-300/70">
              autonomous business os
            </p>
          </div>
        </div>

        <div className="max-w-xl">
          <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-teal-300/20 bg-teal-300/[0.06] px-3 py-1 text-[11px] text-teal-200">
            <Sparkles className="size-3.5" />
            A workforce, not another chatbot
          </div>
          <h1 className="text-4xl font-semibold leading-[1.08] tracking-tight text-white xl:text-5xl">
            Run your businesses with an
            <span className="text-glow text-teal-300"> AI workforce</span> that reports to you.
          </h1>
          <p className="mt-5 max-w-lg text-sm leading-relaxed text-slate-400">
            Research, strategy, content, publishing, monetization, and finance — executed by
            specialized AI employees with budgets, quality gates, and human approval on high-risk
            actions.
          </p>

          <div className="mt-8 grid grid-cols-2 gap-3">
            {[
              { icon: Bot, title: "44 specialists", copy: "Strategy to publishing" },
              { icon: Command, title: "Command center", copy: "Plain-language delegation" },
              { icon: LineChart, title: "Auditable revenue", copy: "Actual vs estimated" },
              { icon: ShieldCheck, title: "Human control", copy: "Approvals on risk" },
            ].map((item) => (
              <div
                key={item.title}
                className="rounded-xl border border-white/8 bg-white/[0.025] p-3.5"
              >
                <item.icon className="size-4 text-teal-300" />
                <p className="mt-2.5 text-xs font-medium text-white">{item.title}</p>
                <p className="mt-0.5 text-[11px] text-slate-500">{item.copy}</p>
              </div>
            ))}
          </div>
        </div>

        <p className="text-[11px] text-slate-600">
          No fabricated metrics. No fake revenue. Every integration state is reported truthfully.
        </p>
      </div>

      <div className="relative flex w-full items-center justify-center px-5 py-10 sm:px-8 lg:w-[44%]">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-3 lg:hidden">
            <span className="flex size-9 items-center justify-center rounded-xl bg-teal-300 text-base font-black text-slate-950">
              K
            </span>
            <div>
              <p className="text-sm font-semibold tracking-[0.18em] text-white">KARYAWAN AI</p>
              <p className="text-[9px] uppercase tracking-[0.24em] text-teal-300/70">
                autonomous business os
              </p>
            </div>
          </div>

          <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-teal-300/80">
            Secure access
          </p>
          <h2 className="mt-2 text-2xl font-semibold tracking-tight text-white">
            Enter the command center
          </h2>
          <p className="mt-2 text-xs leading-relaxed text-slate-500">
            Sign in to your workspace.
          </p>

          <form onSubmit={handleSubmit} className="mt-7 space-y-4">
            <Field label="Work email">
              <Input
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="owner@example.com"
              />
            </Field>
            <Field label="Password">
              <Input
                type="password"
                autoComplete="current-password"
                required
                minLength={8}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="••••••••••••"
              />
            </Field>

            {error ? (
              <div className="rounded-lg border border-rose-400/25 bg-rose-400/10 px-3 py-2.5 text-xs text-rose-200">
                {error}
              </div>
            ) : null}

            <Button type="submit" size="lg" className="w-full" loading={submitting}>
              Sign in <ArrowRight className="size-4" />
            </Button>
          </form>

          <p className="mt-6 text-center text-xs text-slate-500">
            New here?{" "}
            <Link href="/register" className="text-teal-300 hover:text-teal-200">
              Create a free workspace
            </Link>
          </p>
          <LegalFooter />
        </div>
      </div>
    </div>
  );
}
