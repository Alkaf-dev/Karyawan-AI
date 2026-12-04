"use client";

import {
  QueryClient,
  QueryClientProvider,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { X } from "lucide-react";

import { api, get, post, tokenStore } from "@/lib/api";
import type { Business, User } from "@/lib/types";
import { cn } from "@/lib/utils";

let browserQueryClient: QueryClient | undefined;

function getQueryClient() {
  if (typeof window === "undefined") return new QueryClient();
  browserQueryClient ??= new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 20_000,
        retry: (failureCount, error) => {
          if (error instanceof Error && "status" in error && error.status === 401) return false;
          return failureCount < 2;
        },
      },
    },
  });
  return browserQueryClient;
}

type AuthContextValue = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName: string) => Promise<void>;
  logout: () => void;
  refreshUser: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();
  const queryClient = useQueryClient();

  const refreshUser = useCallback(async () => {
    if (!tokenStore.access()) {
      setUser(null);
      return;
    }
    const current = await get<User>("/auth/me");
    setUser(current);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        if (!tokenStore.access()) return;
        const current = await get<User>("/auth/me");
        if (!cancelled) setUser(current);
      } catch {
        tokenStore.clear();
        if (!cancelled) setUser(null);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      const tokens = await api<{ access_token: string; refresh_token: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
        retryOn401: false,
      });
      tokenStore.set(tokens.access_token, tokens.refresh_token);
      const current = await get<User>("/auth/me");
      setUser(current);
      queryClient.clear();
      router.replace("/");
    },
    [queryClient, router],
  );

  const register = useCallback(
    async (email: string, password: string, fullName: string) => {
      const tokens = await api<{ access_token: string; refresh_token: string }>("/auth/register", {
        method: "POST",
        body: JSON.stringify({ email, password, full_name: fullName }),
        retryOn401: false,
      });
      tokenStore.set(tokens.access_token, tokens.refresh_token);
      const current = await get<User>("/auth/me");
      setUser(current);
      queryClient.clear();
      router.replace("/businesses");
    },
    [queryClient, router],
  );

  const logout = useCallback(() => {
    tokenStore.clear();
    setUser(null);
    queryClient.clear();
    router.replace("/login");
  }, [queryClient, router]);

  const value = useMemo(
    () => ({ user, loading, login, register, logout, refreshUser }),
    [user, loading, login, register, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}

type BusinessContextValue = {
  businesses: Business[];
  business: Business | null;
  businessId: string | null;
  loading: boolean;
  error: unknown;
  selectBusiness: (id: string) => void;
  refreshBusinesses: () => Promise<unknown>;
};

const BusinessContext = createContext<BusinessContextValue | null>(null);

const subscribeToHydration = () => () => {};
const getHydrated = () => true;
const getServerHydrated = () => false;

function BusinessProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [preferredBusinessId, setPreferredBusinessId] = useState<string | null>(null);
  const hydrated = useSyncExternalStore(subscribeToHydration, getHydrated, getServerHydrated);

  const query = useQuery({
    queryKey: ["businesses", user?.id],
    queryFn: () => get<Business[]>("/businesses"),
    enabled: Boolean(user),
  });

  const businesses = useMemo(() => query.data ?? [], [query.data]);

  const storedBusinessId = useMemo(() => {
    if (!hydrated || typeof window === "undefined") return null;
    return window.localStorage.getItem("karyawan.business_id");
  }, [hydrated]);

  const business =
    businesses.find((item) => item.id === (preferredBusinessId ?? storedBusinessId)) ??
    businesses[0] ??
    null;
  const businessId = business?.id ?? null;

  useEffect(() => {
    if (typeof window === "undefined" || !businessId) return;
    window.localStorage.setItem("karyawan.business_id", businessId);
  }, [businessId]);

  const selectBusiness = useCallback((id: string) => setPreferredBusinessId(id), []);

  const refreshBusinesses = useCallback(async () => {
    await queryClient.invalidateQueries({ queryKey: ["businesses", user?.id] });
  }, [queryClient, user?.id]);

  const value = useMemo(
    () => ({
      businesses,
      business,
      businessId,
      loading: query.isPending && Boolean(user),
      error: query.error,
      selectBusiness,
      refreshBusinesses,
    }),
    [businesses, business, businessId, query.isPending, query.error, user, selectBusiness, refreshBusinesses],
  );

  return <BusinessContext.Provider value={value}>{children}</BusinessContext.Provider>;
}

export function useBusiness() {
  const context = useContext(BusinessContext);
  if (!context) throw new Error("useBusiness must be used within BusinessProvider");
  return context;
}

type ToastTone = "success" | "error" | "info";
type ToastItem = { id: number; title: string; description?: string; tone: ToastTone };
type ToastContextValue = {
  toast: (input: { title: string; description?: string; tone?: ToastTone }) => void;
};

const ToastContext = createContext<ToastContextValue | null>(null);

function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const toast = useCallback(
    (input: { title: string; description?: string; tone?: ToastTone }) => {
      const id = Date.now() + Math.random();
      setToasts((current) => [...current, { id, tone: "info", ...input }]);
      window.setTimeout(() => {
        setToasts((current) => current.filter((item) => item.id !== id));
      }, 4500);
    },
    [],
  );

  const value = useMemo(() => ({ toast }), [toast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[100] flex w-full max-w-sm flex-col gap-2">
        {toasts.map((item) => (
          <div
            key={item.id}
            className={cn(
              "pointer-events-auto flex items-start gap-3 rounded-xl border p-4 text-sm shadow-2xl backdrop-blur",
              item.tone === "success" && "border-emerald-400/30 bg-emerald-950/80",
              item.tone === "error" && "border-rose-400/30 bg-rose-950/80",
              item.tone === "info" && "border-teal-400/30 bg-slate-950/90",
            )}
          >
            <span
              className={cn(
                "mt-1 size-2 shrink-0 rounded-full",
                item.tone === "success" && "bg-emerald-400",
                item.tone === "error" && "bg-rose-400",
                item.tone === "info" && "bg-teal-400",
              )}
            />
            <div className="min-w-0 flex-1">
              <p className="font-medium text-white">{item.title}</p>
              {item.description ? (
                <p className="mt-0.5 text-xs leading-relaxed text-slate-300">{item.description}</p>
              ) : null}
            </div>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => setToasts((current) => current.filter((entry) => entry.id !== item.id))}
              className="text-slate-400 transition hover:text-white"
            >
              <X className="size-4" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) throw new Error("useToast must be used within ToastProvider");
  return context;
}

export function Providers({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={getQueryClient()}>
      <ToastProvider>
        <AuthProvider>
          <BusinessProvider>{children}</BusinessProvider>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}

export { post };
