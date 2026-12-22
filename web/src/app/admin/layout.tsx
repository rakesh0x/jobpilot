"use client";

import { useAuth } from "@/lib/providers";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Button } from "@/components/ui/button";
import Link from "next/link";
import { ArrowLeft, Shield } from "lucide-react";

export default function AdminLayout({ children }: LayoutProps<"/admin">) {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && (!user || !user.is_admin)) {
      router.replace("/app");
    }
  }, [user, loading, router]);

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="animate-spin h-8 w-8 border-4 border-primary border-t-transparent rounded-full" />
      </div>
    );
  }

  if (!user?.is_admin) return null;

  return (
    <div className="min-h-screen">
      <header className="bg-sidebar text-sidebar-accent-foreground px-4 h-14 flex items-center gap-3">
        <Button
          variant="ghost"
          size="icon"
          aria-label="Back to the app"
          className="hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
          render={<Link href="/app" />}
          nativeButton={false}
        >
          <ArrowLeft className="h-4 w-4" />
        </Button>
        <Shield className="h-5 w-5" />
        <span className="font-bold">Admin</span>
      </header>
      <main>{children}</main>
    </div>
  );
}
