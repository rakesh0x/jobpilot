"use client";

import Link from "next/link";
import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/lib/providers";
import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/components/theme-toggle";
import { LayoutDashboard, Search, FolderKanban, UserCircle, Settings, LogOut, Shield } from "lucide-react";
import { Logo } from "@/components/logo";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/app", label: "Overview", icon: LayoutDashboard },
  { href: "/app/jobs", label: "Discover", icon: Search },
  { href: "/app/applications", label: "Applications", icon: FolderKanban },
  { href: "/app/profile", label: "Profile", icon: UserCircle },
  { href: "/app/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname().replace(/(.)\/$/, "$1"); // export uses trailing slashes

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="animate-spin h-8 w-8 border-4 border-primary border-t-transparent rounded-full" />
      </div>
    );
  }

  if (!user) return null;

  const isActive = (href: string) =>
    href === "/app" ? pathname === "/app" : pathname.startsWith(href) || pathname === href.replace(/s$/, ""); // /app/job, /app/application

  const items = user.is_admin ? [...NAV, { href: "/admin/sources", label: "Admin", icon: Shield }] : NAV;
  const quiet =
    "text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground dark:hover:bg-sidebar-accent";

  return (
    <div className="flex min-h-dvh">
      <aside className="sticky top-0 hidden h-dvh w-56 shrink-0 flex-col bg-sidebar text-sidebar-foreground md:flex">
        <Link href="/app" className="flex h-16 items-center px-5 text-sidebar-accent-foreground">
          <Logo />
        </Link>
        <nav aria-label="Main" className="flex-1 space-y-0.5 px-3 py-2">
          {items.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              aria-current={isActive(item.href) ? "page" : undefined}
              className={cn(
                "flex h-10 items-center gap-3 rounded-md px-3 text-sm transition-colors",
                isActive(item.href)
                  ? "bg-sidebar-accent font-semibold text-sidebar-accent-foreground"
                  : "hover:bg-sidebar-accent/60 hover:text-sidebar-accent-foreground",
              )}
            >
              <item.icon className={cn("size-4", isActive(item.href) && "text-signal")} />
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="flex items-center gap-1 border-t border-sidebar-border p-3">
          <p className="min-w-0 flex-1 truncate px-2 text-xs" title={user.email}>
            {user.email}
          </p>
          <ThemeToggle className={quiet} />
          <Button variant="ghost" size="icon" aria-label="Sign out" className={quiet} onClick={logout}>
            <LogOut />
          </Button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between bg-sidebar px-4 text-sidebar-accent-foreground md:hidden">
          <Link href="/app" className="flex">
            <Logo />
          </Link>
          <div className="flex items-center gap-1">
            <ThemeToggle className={quiet} />
            <Button variant="ghost" size="icon" aria-label="Sign out" className={quiet} onClick={logout}>
              <LogOut />
            </Button>
          </div>
        </header>

        <main className="flex-1 pb-16 md:pb-0">{children}</main>

        <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-40 flex h-16 border-t bg-card md:hidden">
          {NAV.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              aria-current={isActive(item.href) ? "page" : undefined}
              className={cn(
                "flex min-w-0 flex-1 flex-col items-center justify-center gap-1 text-[11px]",
                isActive(item.href) ? "font-semibold" : "text-muted-foreground",
              )}
            >
              <item.icon className={cn("size-5", isActive(item.href) && "text-signal-text")} />
              <span className="max-w-full truncate">{item.label}</span>
            </Link>
          ))}
        </nav>
      </div>
    </div>
  );
}
