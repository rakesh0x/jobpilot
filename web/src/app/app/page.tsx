"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { FollowUp, Overview } from "@/lib/types";
import { timeAgo } from "@/lib/format";
import { ScoreRing } from "@/components/score-ring";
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
  MessagesSquare,
} from "lucide-react";

export default function OverviewPage() {
  const { data, isLoading, refetch } = useQuery({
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

  if (!data) {
    return (
      <div className="p-6 space-y-3 text-muted-foreground">
        <p>We couldn&apos;t load your overview.</p>
        <Button variant="outline" onClick={() => refetch()}>
          Try again
        </Button>
      </div>
    );
  }

  const { counts, sync } = data;
  const stats = [
    { label: "Matches", value: counts.visible_matches, icon: Target, href: "/app/jobs" },
    { label: "Saved", value: counts.saved, icon: Bookmark, href: "/app/jobs?saved=true" },
    { label: "Applications", value: counts.applications, icon: Briefcase, href: "/app/applications" },
    { label: "Applied", value: counts.applied, icon: Send, href: "/app/applications" },
    { label: "Interviews", value: counts.interviews, icon: MessagesSquare, href: "/app/applications" },
  ];
  const enabled = sync.sources.filter((s) => s.enabled);
  const paused = enabled.filter((s) => s.paused).length;
  const followUps = data.follow_ups as unknown as FollowUp[];

  return (
    <div className="p-4 md:p-6 space-y-6">
      <h1 className="text-2xl font-bold">Overview</h1>

      {!data.profile_complete && (
        <Alert>
          <Sparkles className="h-4 w-4" />
          <AlertDescription>
            <span>
              Add your skills, target roles and location to get better matches.{" "}
              <Link href="/onboarding" className="underline">
                Finish your profile
              </Link>
            </span>
          </AlertDescription>
        </Alert>
      )}

      {sync.overdue && (
        <Alert variant="destructive">
          <AlertTriangle className="h-4 w-4" />
          <AlertDescription>
            Job discovery is delayed
            {sync.last_successful_run_at ? `. Last updated ${timeAgo(sync.last_successful_run_at)}.` : "."}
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

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Top matches</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          {data.top_matches.length === 0 && (
            <p className="text-sm text-muted-foreground">
              No matches yet. {data.next_run_hint ?? "Complete your profile to see jobs here."}
            </p>
          )}
          {data.top_matches.map((job) => (
            <Link
              key={job.id}
              href={`/app/job?id=${job.id}`}
              className="flex items-center gap-3 rounded-md p-2 hover:bg-accent"
            >
              {job.match && <ScoreRing score={job.match.score} size={36} />}
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">{job.title}</p>
                <p className="truncate text-xs text-muted-foreground">
                  {[job.company?.name, job.location].filter(Boolean).join(" · ")}
                </p>
              </div>
            </Link>
          ))}
        </CardContent>
      </Card>

      {followUps.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Follow-ups</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1">
            {followUps.map((f) => (
              <Link
                key={f.application_id}
                href={`/app/application?id=${f.application_id}`}
                className="flex items-center justify-between gap-3 rounded-md p-2 text-sm hover:bg-accent"
              >
                <span className="truncate">{f.job_title}</span>
                <Badge variant={f.overdue ? "destructive" : "secondary"}>
                  {f.next_follow_up_at && new Date(f.next_follow_up_at).toLocaleDateString()}
                </Badge>
              </Link>
            ))}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Job sources</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <div className="flex items-center gap-2">
            <CheckCircle className="h-4 w-4 text-green-500" />
            {enabled.length - paused} of {sync.sources.length} sources active
            {paused > 0 && <Badge variant="secondary">{paused} paused</Badge>}
          </div>
          <p className="text-muted-foreground">
            Last sync: {timeAgo(sync.last_successful_run_at, "not yet")}
            {data.next_run_hint && `. ${data.next_run_hint}`}
          </p>
        </CardContent>
      </Card>

      <div className="flex flex-wrap gap-3">
        <Button render={<Link href="/app/jobs" />} nativeButton={false}>Discover jobs</Button>
        <Button variant="outline" render={<Link href="/app/applications" />} nativeButton={false}>Applications</Button>
        <Button variant="outline" render={<Link href="/app/profile" />} nativeButton={false}>Profile</Button>
      </div>
    </div>
  );
}
