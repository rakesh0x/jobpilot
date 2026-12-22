"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { PageHeader } from "@/components/section";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { formatDate, humanize, timeAgo } from "@/lib/format";
import { APPLICATION_STATUSES, type Application, type ApplicationStatus } from "@/lib/types";

// How far along a stage is, shown as a filled share of its header line.
const PROGRESS: Record<ApplicationStatus, number> = {
  interested: 15,
  saved: 15,
  preparing: 30,
  applied: 50,
  assessment: 65,
  interview: 80,
  offer: 100,
  rejected: 0,
  withdrawn: 0,
};

function AppCard({ app }: { app: Application }) {
  return (
    <Link
      href={`/app/application?id=${app.id}`}
      className="block rounded-lg border bg-card p-4 transition-colors hover:border-foreground/30"
    >
      <h3 className="leading-snug font-semibold">{app.job?.title ?? "Job no longer available"}</h3>
      <p className="mt-0.5 text-sm text-muted-foreground">{app.job?.company?.name}</p>
      {app.notes && <p className="mt-2 line-clamp-2 text-sm">{app.notes}</p>}
      <p className="mt-3 text-xs text-muted-foreground">
        {app.next_follow_up_at
          ? `Follow up ${formatDate(app.next_follow_up_at)}`
          : `Updated ${timeAgo(app.updated_at)}`}
      </p>
    </Link>
  );
}

export default function ApplicationsPage() {
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["applications"],
    queryFn: () => api.get<Application[]>("/applications"),
  });
  const stages = APPLICATION_STATUSES.map((status) => ({
    status,
    apps: (data ?? []).filter((a) => a.status === status),
  })).filter((s) => s.apps.length > 0);

  return (
    <div className="px-4 pb-10 md:px-8">
      <PageHeader title="Applications">
        <Button variant="outline" render={<Link href="/app/jobs" />} nativeButton={false}>
          Find jobs
        </Button>
      </PageHeader>

      {isLoading && (
        <div className="mt-4 grid gap-6 sm:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-40" />
          ))}
        </div>
      )}
      {isError && (
        <div className="space-y-3 py-16 text-center text-muted-foreground">
          <p>We couldn&apos;t load your applications.</p>
          <Button variant="outline" onClick={() => refetch()}>
            Try again
          </Button>
        </div>
      )}
      {data && data.length === 0 && (
        <div className="mx-auto max-w-md space-y-3 py-20 text-center">
          <h2 className="text-xl font-bold">Nothing in progress</h2>
          <p className="text-muted-foreground">
            Open a job and choose Prepare. It will show up here with its documents, notes and history.
          </p>
          <Button variant="signal" render={<Link href="/app/jobs" />} nativeButton={false}>
            Browse jobs
          </Button>
        </div>
      )}

      <div className="mt-4 grid gap-8 md:grid-flow-col md:auto-cols-[minmax(15rem,20rem)] md:gap-6 md:overflow-x-auto md:pb-4">
        {stages.map(({ status, apps }) => (
          <section key={status} aria-labelledby={`stage-${status}`}>
            <div className="mb-3">
              <div className="flex items-baseline justify-between">
                <h2 id={`stage-${status}`} className="font-semibold">
                  {humanize(status)}
                </h2>
                <span className="font-mono text-sm text-muted-foreground">{apps.length}</span>
              </div>
              <div className="mt-2 h-1 rounded-full bg-foreground/10" aria-hidden>
                <div className="h-full rounded-full bg-signal" style={{ width: `${PROGRESS[status]}%` }} />
              </div>
            </div>
            <div className="space-y-3">
              {apps.map((app) => (
                <AppCard key={app.id} app={app} />
              ))}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}
