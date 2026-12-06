"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Sparkles } from "lucide-react";
import Link from "next/link";

import { LegalFooter } from "@/components/legal-footer";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/providers";
import { Button, Field, Input } from "@/components/ui";
import { get } from "@/lib/api";
import { apiErrorMessage } from "@/lib/utils";

export default function RegisterPage() {
  const { user, loading, register } = useAuth();
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const config = useQuery({
    queryKey: ["auth-config"],
    queryFn: () => get<{ signup_enabled: boolean; trial_days: number }>("/auth/config"),
  });

  useEffect(() => {
    if (!loading && user) router.replace("/");
  }, [loading, user, router]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await register(email.trim(), password, fullName.trim());
    } catch (caught) {
      setError(apiErrorMessage(caught));
    } finally {
      setSubmitting(false);
    }
  }

  const disabled = config.data && !config.data.signup_enabled;

  return (
    <div className="relative flex min-h-screen items-center justify-center px-5 py-10">
      <div className="grid-noise pointer-events-none absolute inset-0 opacity-60" />
      <div className="relative w-full max-w-sm">
        <div className="mb-8 flex items-center gap-3">
          <span className="flex size-9 items-center justify-center rounded-xl bg-teal-300 text-base font-black text-slate-950">
            K
          </span>
          <p className="text-sm font-semibold tracking-[0.18em] text-white">KARYAWAN AI</p>
        </div>

        {config.data?.trial_days ? (
          <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-teal-300/20 bg-teal-300/[0.06] px-3 py-1 text-[11px] text-teal-200">
            <Sparkles className="size-3.5" />
            {config.data.trial_days}-day free trial, no card required
          </div>
        ) : null}
        <h1 className="text-2xl font-semibold tracking-tight text-white">Create your workspace</h1>
        <p className="mt-2 text-xs leading-relaxed text-slate-500">
          Hire an AI workforce for your business. You can upgrade or stay on the free plan at any time.
        </p>

        {disabled ? (
          <div className="mt-7 rounded-lg border border-amber-400/25 bg-amber-400/10 px-3 py-2.5 text-xs text-amber-200">
            Sign-up is closed on this server. Ask the administrator for an account.
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="mt-7 space-y-4">
            <Field label="Full name">
              <Input required minLength={2} value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </Field>
            <Field label="Email">
              <Input
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </Field>
            <Field label="Password" hint="At least 8 characters.">
              <Input
                type="password"
                autoComplete="new-password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
            {error ? (
              <div className="rounded-lg border border-rose-400/25 bg-rose-400/10 px-3 py-2.5 text-xs text-rose-200">
                {error}
              </div>
            ) : null}
            <Button type="submit" size="lg" className="w-full" loading={submitting}>
              Start free <ArrowRight className="size-4" />
            </Button>
          </form>
        )}

        <p className="mt-6 text-center text-xs text-slate-500">
          Already have an account?{" "}
          <Link href="/login" className="text-teal-300 hover:text-teal-200">
            Sign in
          </Link>
        </p>
        <LegalFooter />
      </div>
    </div>
  );
}
