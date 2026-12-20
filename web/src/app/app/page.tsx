"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Overview } from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import Link from "next/link";
import {
  Briefcase,
  Target,
  Bookmark,
  Send,
  Sparkles,
  AlertTriangle,
  CheckCircle,
} from "lucide-react";

function timeAgo(date: string) {
  const diff = Date.now() - new Date(date).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

export default function OverviewPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["overview"],
    queryFn: () => api.get<Overview>("/overview"),
  });

  if (isLoading) {
    return (
      <div className="p-4 md:p-6 space-y-6">
        <Skeleton className="h-8 w-48" />
        <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
      </div>
    );
  }

  if (!data) return null;

  const stats = [
    {
      label: "Total Jobs",
      value: data.total_jobs,
      icon: Briefcase,
      href: "/app/jobs",
    },
    {
      label: "Matches",
      value: data.visible_matches,
      icon: Target,
      href: "/app/jobs",
    },
    {
      label: "Saved",
      value: data.saved_count,
      icon: Bookmark,
      href: "/app/jobs?saved=true",
    },
    {
      label: "Applied",
      value: data.applied_count,
      icon: Send,
      href: "/app/applications",
    },
    {
      label: "New",
      value: data.new_since_last_visit,
      icon: Sparkles,
      href: "/app/jobs?sort=newest",
    },
  ];

  return (
    <div className="p-4 md:p-6 space-y-6">
      <h1 className="text-2xl font-bold">Overview</h1>

      {data.sync_status.overdue && (
        <Alert variant="destructive">
          <AlertTriangle className="h-4 w-4" />
          <AlertDescription>
            Job discovery delayed
            {data.sync_status.last_success_at
              ? ` — last updated ${timeAgo(data.sync_status.last_success_at)}`
              : ""}
          </AlertDescription>
        </Alert>
      )}

      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        {stats.map((s) => (
          <Link key={s.label} href={s.href}>
            <Card className="hover:border-primary/50 transition-colors cursor-pointer">
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-2">
                  <s.icon className="h-4 w-4" />
                  {s.label}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{s.value.toLocaleString()}</div>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>

      {/* Sync status */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Source Health</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <div className="flex items-center gap-2">
            <CheckCircle className="h-4 w-4 text-green-500" />
            <span className="text-sm">
              {data.sync_status.sources_ok} / {data.sync_status.sources_total} sources
              active
            </span>
            {data.sync_status.sources_paused > 0 && (
              <Badge variant="secondary">
                {data.sync_status.sources_paused} paused
              </Badge>
            )}
          </div>
          {data.sync_status.last_success_at && (
            <p className="text-sm text-muted-foreground">
              Last sync: {timeAgo(data.sync_status.last_success_at)}
            </p>
          )}
        </CardContent>
      </Card>

      {/* Quick actions */}
      <div className="flex flex-wrap gap-3">
        <Button render={<Link href="/app/jobs" />}>Discover Jobs</Button>
        <Button variant="outline" render={<Link href="/app/applications" />}>Applications</Button>
        <Button variant="outline" render={<Link href="/app/profile" />}>Profile</Button>
      </div>
    </div>
  );
}
