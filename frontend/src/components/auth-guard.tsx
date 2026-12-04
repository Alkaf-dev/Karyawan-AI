"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useAuth } from "@/components/providers";
import { Spinner } from "@/components/ui";

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 text-slate-400">
        <div className="relative flex size-14 items-center justify-center rounded-2xl border border-teal-300/20 bg-teal-300/5">
          <Spinner className="size-6 text-teal-300" />
        </div>
        <p className="text-xs uppercase tracking-[0.25em]">Booting command center</p>
      </div>
    );
  }

  if (!user) return null;
  return <>{children}</>;
}
