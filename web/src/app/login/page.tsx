"use client";

import { useState, useEffect, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/lib/providers";
import { api, errorMessage } from "@/lib/api";
import type { AuthResponse, Profile } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ExampleMatch } from "@/components/example-match";
import { Logo } from "@/components/logo";
import Link from "next/link";

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="flex items-center justify-center min-h-screen">
          <div className="animate-spin h-8 w-8 border-4 border-primary border-t-transparent rounded-full" />
        </div>
      }
    >
      <LoginInner />
    </Suspense>
  );
}

function LoginInner() {
  const searchParams = useSearchParams();
  const [mode, setMode] = useState<"login" | "register">(
    searchParams.get("mode") === "register" ? "register" : "login",
  );
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const auth = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (auth.loading || !auth.user) return;
    // New accounts go through onboarding first; also covers a fresh login below.
    api
      .get<Profile>("/profile")
      .then((p) => router.replace(p.target_roles.length || p.skills.length ? "/app" : "/onboarding"))
      .catch(() => router.replace("/app"));
  }, [auth.loading, auth.user, router]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const endpoint = mode === "register" ? "/auth/register" : "/auth/login";
      const res = await api.post<AuthResponse>(endpoint, { email, password });
      auth.login(res.token, res.user);
    } catch (err) {
      setError(errorMessage(err));
      setSubmitting(false);
    }
  }

  if (auth.loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="animate-spin h-8 w-8 border-4 border-primary border-t-transparent rounded-full" />
      </div>
    );
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-2">
      <aside className="hidden flex-col justify-between bg-sidebar p-10 text-sidebar-accent-foreground lg:flex">
        <Link href="/" className="self-start">
          <Logo />
        </Link>
        <div className="mx-auto w-full max-w-lg">
          <ExampleMatch />
        </div>
        <p className="text-sm text-sidebar-foreground">Scores come from fixed rules you can see and change.</p>
      </aside>
      <main className="flex flex-col px-5 py-8">
        <Link href="/" className="self-start lg:hidden">
          <Logo />
        </Link>
        <div className="m-auto w-full max-w-sm py-10">
          <h1 className="mb-6 text-3xl font-bold">{mode === "register" ? "Create your account" : "Sign in"}</h1>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="email">Email</Label>
              <Input
                id="email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                autoComplete="email"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                required
                minLength={mode === "register" ? 8 : undefined}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === "register" ? "At least 8 characters" : undefined}
                autoComplete={mode === "register" ? "new-password" : "current-password"}
              />
            </div>
            {error && <p className="text-sm text-destructive">{error}</p>}
            <Button type="submit" variant="signal" size="lg" className="w-full" disabled={submitting}>
              {submitting ? "One moment…" : mode === "register" ? "Create account" : "Sign in"}
            </Button>
          </form>
          <div className="mt-4 text-center text-sm text-muted-foreground">
            {mode === "register" ? (
              <>
                Already have an account?{" "}
                <button
                  type="button"
                  className="text-primary underline-offset-4 hover:underline"
                  onClick={() => {
                    setMode("login");
                    setError(null);
                  }}
                >
                  Sign in
                </button>
              </>
            ) : (
              <>
                Don&apos;t have an account?{" "}
                <button
                  type="button"
                  className="text-primary underline-offset-4 hover:underline"
                  onClick={() => {
                    setMode("register");
                    setError(null);
                  }}
                >
                  Sign up
                </button>
              </>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
