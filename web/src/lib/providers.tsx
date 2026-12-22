"use client";

import { QueryClient, QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { useState, createContext, useContext, useCallback, useEffect } from "react";
import { api, ApiError, setToken, getToken } from "./api";
import type { User } from "./types";
import { Toaster } from "@/components/ui/sonner";

interface AuthCtx {
  user: User | null;
  loading: boolean;
  login: (token: string, user: User) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthCtx>({
  user: null,
  loading: true,
  login: () => {},
  logout: () => {},
});

export function useAuth() {
  return useContext(AuthContext);
}

function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const queryClient = useQueryClient();

  useEffect(() => {
    if (!getToken()) {
      setLoading(false);
      return;
    }
    api
      .get<User>("/auth/me")
      .then(setUser)
      .catch((err) => {
        // Only a rejected token ends the session; an unreachable server must not.
        if (err instanceof ApiError && err.status === 401) setToken(null);
      })
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback((token: string, u: User) => {
    setToken(token);
    setUser(u);
  }, []);

  const logout = useCallback(() => {
    api.post("/auth/logout").catch(() => {});
    setToken(null);
    setUser(null);
    queryClient.clear(); // never show one account's data to the next
  }, [queryClient]);

  return (
    <AuthContext.Provider value={{ user, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

// The free API host sleeps when idle and takes up to a minute to wake. Say so without
// hiding the page: requests already in flight complete once it is up.
function WarmupNotice() {
  const [waking, setWaking] = useState(false);

  useEffect(() => {
    let done = false;
    let retry: ReturnType<typeof setTimeout>;
    const slow = setTimeout(() => !done && setWaking(true), 2500);
    const check = async (attempt: number) => {
      const ok = await api.healthz().catch(() => false);
      if (done) return;
      if (ok || attempt >= 20) {
        done = true;
        clearTimeout(slow);
        setWaking(false);
      } else {
        setWaking(true);
        retry = setTimeout(() => check(attempt + 1), 3000);
      }
    };
    check(1);
    return () => {
      done = true;
      clearTimeout(slow);
      clearTimeout(retry);
    };
  }, []);

  if (!waking) return null;
  return (
    <div role="status" className="fixed inset-x-0 top-0 z-50 bg-primary px-4 py-2 text-center text-sm text-primary-foreground">
      Waking up the server… this can take up to a minute.
    </div>
  );
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            retry: 1,
          },
        },
      }),
  );

  return (
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem>
      <QueryClientProvider client={queryClient}>
        <WarmupNotice />
        <AuthProvider>{children}</AuthProvider>
        <Toaster />
      </QueryClientProvider>
    </ThemeProvider>
  );
}
