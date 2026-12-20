"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Application } from "@/lib/types";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

import { Skeleton } from "@/components/ui/skeleton";
import { ScrollArea, ScrollBar } from "@/components/ui/scroll-area";
import Link from "next/link";
import { Plus } from "lucide-react";

const STATUSES = [
  "interested",
  "saved",
  "preparing",
  "applied",
  "assessment",
  "interview",
  "offer",
  "rejected",
  "withdrawn",
] as const;

const STATUS_COLORS: Record<string, string> = {
  interested: "bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-200",
  saved: "bg-yellow-100 text-yellow-800 dark:bg-yellow-900 dark:text-yellow-200",
  preparing: "bg-purple-100 text-purple-800 dark:bg-purple-900 dark:text-purple-200",
  applied: "bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-200",
  assessment: "bg-orange-100 text-orange-800 dark:bg-orange-900 dark:text-orange-200",
  interview: "bg-cyan-100 text-cyan-800 dark:bg-cyan-900 dark:text-cyan-200",
  offer: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900 dark:text-emerald-200",
  rejected: "bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-200",
  withdrawn: "bg-gray-100 text-gray-800 dark:bg-gray-800 dark:text-gray-200",
};

function timeAgo(date: string) {
  const diff = Date.now() - new Date(date).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

function AppCard({ app }: { app: Application }) {
  return (
    <Link href={`/app/application?id=${app.id}`}>
      <Card className="hover:border-primary/50 transition-colors cursor-pointer">
        <CardContent className="p-3 space-y-1">
          <p className="font-medium text-sm truncate">{app.job_title}</p>
          <p className="text-xs text-muted-foreground truncate">{app.company_name}</p>
          <div className="flex items-center justify-between">
            <span className="text-xs text-muted-foreground">
              {timeAgo(app.updated_at)}
            </span>
            {app.applied_at && (
              <span className="text-xs text-muted-foreground">
                Applied {timeAgo(app.applied_at)}
              </span>
            )}
          </div>
          {app.notes && (
            <p className="text-xs text-muted-foreground line-clamp-2">{app.notes}</p>
          )}
        </CardContent>
      </Card>
    </Link>
  );
}

export default function ApplicationsPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["applications"],
    queryFn: () => api.get<Application[]>("/applications"),
  });

  if (isLoading) {
    return (
      <div className="p-4 md:p-6 space-y-4">
        <Skeleton className="h-8 w-48" />
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-40" />
          ))}
        </div>
      </div>
    );
  }

  const apps = data ?? [];
  const grouped = STATUSES.reduce(
    (acc, s) => {
      acc[s] = apps.filter((a) => a.status === s);
      return acc;
    },
    {} as Record<string, Application[]>,
  );

  const nonEmpty = STATUSES.filter((s) => grouped[s].length > 0);

  return (
    <div className="p-4 md:p-6 space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Applications</h1>
        <Link
          href="/app/jobs"
          className="inline-flex items-center justify-center h-7 gap-1 rounded-[min(var(--radius-md),12px)] px-2.5 text-[0.8rem] font-medium bg-primary text-primary-foreground hover:bg-primary/80"
        >
          <Plus className="h-4 w-4" />
          Find Jobs
        </Link>
      </div>

      {apps.length === 0 ? (
        <div className="text-center py-16 text-muted-foreground">
          <p>No applications yet.</p>
          <p className="text-sm mt-1">
            Start by discovering jobs and preparing applications.
          </p>
          <Link
            href="/app/jobs"
            className="mt-4 inline-flex items-center justify-center h-8 gap-1.5 px-2.5 rounded-lg font-medium bg-primary text-primary-foreground hover:bg-primary/80"
          >
            Discover Jobs
          </Link>
        </div>
      ) : (
        <>
          {/* Desktop: kanban */}
          <ScrollArea className="hidden md:block">
            <div className="flex gap-4 pb-4" style={{ minWidth: nonEmpty.length * 260 }}>
              {nonEmpty.map((status) => (
                <div key={status} className="w-64 shrink-0">
                  <div className="flex items-center gap-2 mb-3">
                    <Badge
                      className={STATUS_COLORS[status] ?? ""}
                      variant="secondary"
                    >
                      {status}
                    </Badge>
                    <span className="text-xs text-muted-foreground">
                      {grouped[status].length}
                    </span>
                  </div>
                  <div className="space-y-2">
                    {grouped[status].map((app) => (
                      <AppCard key={app.id} app={app} />
                    ))}
                  </div>
                </div>
              ))}
            </div>
            <ScrollBar orientation="horizontal" />
          </ScrollArea>

          {/* Mobile: list */}
          <div className="md:hidden space-y-4">
            {nonEmpty.map((status) => (
              <div key={status}>
                <div className="flex items-center gap-2 mb-2">
                  <Badge
                    className={STATUS_COLORS[status] ?? ""}
                    variant="secondary"
                  >
                    {status}
                  </Badge>
                  <span className="text-xs text-muted-foreground">
                    {grouped[status].length}
                  </span>
                </div>
                <div className="space-y-2">
                  {grouped[status].map((app) => (
                    <AppCard key={app.id} app={app} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
