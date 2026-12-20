"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { useState, createContext, useContext, useCallback, useEffect } from "react";
import { api, setToken, getToken } from "./api";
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

  useEffect(() => {
    if (!getToken()) {
      setLoading(false);
      return;
    }
    api
      .get<{ user: User }>("/auth/me")
      .then((r) => setUser(r.user))
      .catch(() => setToken(null))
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
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

// Warmup: check if API is awake
function WarmupProvider({ children }: { children: React.ReactNode }) {
  const [awake, setAwake] = useState(true);

  useEffect(() => {
    let cancelled = false;
    let attempts = 0;
    const check = async () => {
      try {
        await api.healthz();
        if (!cancelled) setAwake(true);
      } catch {
        if (!cancelled) {
          setAwake(false);
          attempts++;
          if (attempts < 20) setTimeout(check, 3000);
        }
      }
    };
    check();
    return () => { cancelled = true; };
  }, []);

  if (!awake) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-center space-y-3">
          <div className="animate-spin h-8 w-8 border-4 border-primary border-t-transparent rounded-full mx-auto" />
          <p className="text-muted-foreground">Waking up the server&hellip;</p>
          <p className="text-xs text-muted-foreground">This may take up to a minute on first load</p>
        </div>
      </div>
    );
  }

  return <>{children}</>;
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
        <WarmupProvider>
          <AuthProvider>{children}</AuthProvider>
        </WarmupProvider>
        <Toaster />
      </QueryClientProvider>
    </ThemeProvider>
  );
}
