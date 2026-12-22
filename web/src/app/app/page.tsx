"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight } from "lucide-react";
import { JobRow } from "@/components/job-row";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { formatDate, timeAgo } from "@/lib/format";
import type { FollowUp, Overview } from "@/lib/types";

export default function OverviewPage() {
  const { data, isLoading, refetch } = useQuery({
    queryKey: ["overview"],
    queryFn: () => api.get<Overview>("/overview"),
  });

  if (isLoading) {
    return (
      <div className="mx-auto max-w-6xl space-y-8 px-4 py-8 md:px-8">
        <Skeleton className="h-10 w-80 max-w-full" />
        <Skeleton className="h-28" />
        <Skeleton className="h-96" />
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
  const stages = [
    { label: "Saved", value: counts.saved, href: "/app/jobs?saved=true" },
    { label: "Tracked", value: counts.applications, href: "/app/applications" },
    { label: "Applied", value: counts.applied, href: "/app/applications" },
    { label: "Interviews", value: counts.interviews, href: "/app/applications" },
    { label: "Offers", value: counts.offers, href: "/app/applications" },
  ];
  const enabled = sync.sources.filter((s) => s.enabled);
  const paused = enabled.filter((s) => s.paused).length;
  const followUps = data.follow_ups as unknown as FollowUp[];
  const n = counts.visible_matches;

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 md:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold">
            {n === 0
              ? "No matches yet"
              : `${n.toLocaleString()} ${n === 1 ? "job matches" : "jobs match"} your profile`}
          </h1>
          <p className="mt-1.5 text-muted-foreground">
            {sync.last_successful_run_at
              ? `Updated ${timeAgo(sync.last_successful_run_at)}`
              : "Waiting for the first update"}
            {data.next_run_hint && `. ${data.next_run_hint}`}
          </p>
        </div>
        <Button variant="signal" size="lg" render={<Link href="/app/jobs" />} nativeButton={false}>
          Browse jobs
          <ArrowRight />
        </Button>
      </header>

      {!data.profile_complete && (
        <div className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-signal/15 px-4 py-3 text-sm">
          <p>Add your skills, target roles and location to get better matches.</p>
          <Link href="/onboarding" className="font-semibold underline underline-offset-4">
            Finish your profile
          </Link>
        </div>
      )}
      {sync.overdue && (
        <p className="mt-6 flex items-center gap-2 text-sm text-destructive">
          <AlertTriangle className="size-4 shrink-0" />
          Job updates are running late, so newer openings may be missing.
        </p>
      )}

      <nav aria-label="Your pipeline" className="mt-8 grid grid-cols-5 divide-x rounded-lg border bg-card">
        {stages.map((s) => (
          <Link
            key={s.label}
            href={s.href}
            className="min-w-0 px-2 py-4 transition-colors first:rounded-l-lg last:rounded-r-lg hover:bg-accent sm:px-5"
          >
            <span className={`block font-mono text-2xl sm:text-3xl ${s.value ? "font-bold" : "text-muted-foreground"}`}>
              {s.value}
            </span>
            <span className="mt-1 block truncate text-xs text-muted-foreground sm:text-sm">{s.label}</span>
          </Link>
        ))}
      </nav>

      <div className="mt-10 grid gap-10 lg:grid-cols-[1fr_18rem]">
        <section className="min-w-0">
          <h2 className="mb-2 text-lg font-semibold">Top matches</h2>
          {data.top_matches.length === 0 ? (
            <p className="text-muted-foreground">Jobs appear here once your profile has skills and target roles.</p>
          ) : (
            <div className="-mx-3 divide-y">
              {data.top_matches.map((job) => (
                <div key={job.id} className="py-1">
                  <JobRow job={job} actions={false} />
                </div>
              ))}
            </div>
          )}
        </section>

        <aside className="space-y-8 text-sm">
          <section>
            <h2 className="mb-2 text-lg font-semibold">Follow-ups</h2>
            {followUps.length === 0 ? (
              <p className="text-muted-foreground">Set a follow-up date on an application to see it here.</p>
            ) : (
              <ul className="divide-y">
                {followUps.map((f) => (
                  <li key={f.application_id}>
                    <Link
                      href={`/app/application?id=${f.application_id}`}
                      className="flex justify-between gap-3 py-2.5 hover:underline"
                    >
                      <span className="truncate">{f.job_title}</span>
                      <span
                        className={`shrink-0 ${f.overdue ? "font-semibold text-destructive" : "text-muted-foreground"}`}
                      >
                        {formatDate(f.next_follow_up_at)}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section>
            <h2 className="mb-2 text-lg font-semibold">Job sources</h2>
            <p className="text-muted-foreground">
              Watching {enabled.length - paused} sources{paused > 0 && `, ${paused} paused after errors`}.
            </p>
          </section>
        </aside>
      </div>
    </div>
  );
}
