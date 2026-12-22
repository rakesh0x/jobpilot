"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation } from "@tanstack/react-query";
import DOMPurify from "dompurify";
import { ArrowUpRight, Bookmark, BookmarkCheck, FileText, Maximize2 } from "lucide-react";
import { toast } from "sonner";
import { MatchFeedback } from "@/components/match-feedback";
import { ScoreBreakdown } from "@/components/score-breakdown";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useJob, useOptimisticToggle } from "@/hooks/use-jobs";
import { api, errorMessage } from "@/lib/api";
import { formatDate, formatSalary, humanize, SOURCE_NAMES, timeAgo } from "@/lib/format";
import type { Application, MatchComponent, MatchExplanation } from "@/lib/types";

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-2 text-sm">
      <dt className="shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-right">{children}</dd>
    </div>
  );
}

const strings = (v: unknown) => (Array.isArray(v) ? (v as string[]) : []);

/** Everything about one job. Lays itself out by its own width: preview pane or full page. */
export function JobDetail({ id, preview = false }: { id: string; preview?: boolean }) {
  const router = useRouter();
  const { data: job, isLoading } = useJob(id);
  const save = useOptimisticToggle("saved", job?.saved ? "unsave" : "save");

  const prepare = useMutation({
    mutationFn: () => api.post<Application>("/applications", { job_id: id, status: "interested" }),
    onSuccess: (app) => router.push(`/app/application?id=${app.id}`),
    onError: (e) => toast.error(errorMessage(e)),
  });

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-4 w-1/3" />
        <Skeleton className="h-52" />
        <Skeleton className="h-72" />
      </div>
    );
  }
  if (!job) {
    return (
      <div className="space-y-3 py-16 text-center text-muted-foreground">
        <p>This job is no longer available.</p>
        <Button variant="outline" render={<Link href="/app/jobs" />} nativeButton={false}>
          Back to jobs
        </Button>
      </div>
    );
  }

  const company = job.company_detail;
  const req = (job.requirements ?? {}) as Record<string, unknown>;
  const required = strings(req.required_skills);
  const nice = strings(req.nice_skills);
  const Title = preview ? "h2" : "h1";

  const openApplication = () => {
    window.open(job.apply_url!, "_blank", "noopener");
    if (job.application_id) api.post(`/applications/${job.application_id}/apply-link-opened`).catch(() => {});
  };

  return (
    <div className="@container">
      <header>
        <div className="flex items-start justify-between gap-4">
          <Title className="text-2xl leading-tight font-bold @2xl:text-3xl">{job.title}</Title>
          {preview && (
            <Button
              variant="ghost"
              size="icon"
              aria-label="Open full page"
              render={<Link href={`/app/job?id=${job.id}`} />}
              nativeButton={false}
            >
              <Maximize2 />
            </Button>
          )}
        </div>
        <p className="mt-1 text-muted-foreground">{[job.company?.name, job.location].filter(Boolean).join(", ")}</p>
        {(job.is_stale || !job.is_active) && (
          <Badge variant="destructive" className="mt-3">
            {job.is_active ? "Old listing" : "No longer listed"}
          </Badge>
        )}
        <div className="mt-5 flex flex-wrap gap-2">
          {job.apply_url && (
            <Button variant="signal" onClick={openApplication}>
              Apply
              <ArrowUpRight />
            </Button>
          )}
          <Button variant="outline" onClick={() => prepare.mutate()} disabled={prepare.isPending}>
            <FileText />
            {job.application_id ? "Open application" : "Prepare"}
          </Button>
          <Button
            variant="outline"
            aria-label={job.saved ? "Unsave job" : "Save job"}
            onClick={() => save.mutate(job.id)}
          >
            {job.saved ? <BookmarkCheck className="text-signal-text" /> : <Bookmark />}
            {job.saved ? "Saved" : "Save"}
          </Button>
        </div>
      </header>

      {job.match && (
        <section aria-label="Match" className="mt-7 space-y-5 rounded-lg border bg-card p-5">
          <ScoreBreakdown
            score={job.match.score}
            components={(job.match.components ?? {}) as unknown as Record<string, MatchComponent>}
            explanation={(job.match.explanation ?? {}) as MatchExplanation}
          />
          <div className="border-t pt-4">
            <MatchFeedback key={job.id} jobId={job.id} />
          </div>
        </section>
      )}

      <div className="mt-8 grid gap-10 @3xl:grid-cols-[1fr_17rem]">
        <div className="min-w-0 space-y-8">
          {(required.length > 0 || nice.length > 0) && (
            <section className="space-y-3">
              <h2 className="text-lg font-semibold">Requirements</h2>
              {[
                { label: "Required", skills: required, variant: "secondary" as const },
                { label: "Nice to have", skills: nice, variant: "outline" as const },
              ].map(
                ({ label, skills, variant }) =>
                  skills.length > 0 && (
                    <div key={label} className="flex flex-wrap items-center gap-1.5 text-sm">
                      <span className="w-24 text-muted-foreground">{label}</span>
                      {skills.map((s) => (
                        <Badge key={s} variant={variant}>
                          {s}
                        </Badge>
                      ))}
                    </div>
                  ),
              )}
            </section>
          )}
          {(job.description_html || job.description) && (
            <section>
              <h2 className="mb-3 text-lg font-semibold">Description</h2>
              {job.description_html ? (
                <div
                  className="rich-text"
                  dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(job.description_html) }}
                />
              ) : (
                <p className="rich-text whitespace-pre-line">{job.description}</p>
              )}
            </section>
          )}
        </div>

        <aside className="space-y-8">
          <section>
            <h2 className="mb-1 text-lg font-semibold">Details</h2>
            <dl className="divide-y">
              {job.remote_type && <Fact label="Workplace">{humanize(job.remote_type)}</Fact>}
              {job.employment_type && <Fact label="Type">{humanize(job.employment_type)}</Fact>}
              {job.experience_level && <Fact label="Level">{humanize(job.experience_level)}</Fact>}
              {req.min_years != null && <Fact label="Experience">{String(req.min_years)}+ years</Fact>}
              {req.education != null && <Fact label="Education">{humanize(String(req.education))}</Fact>}
              {formatSalary(job) && <Fact label="Salary">{formatSalary(job)}</Fact>}
              <Fact label="Hiring confidence">
                {job.confidence_band}, {job.hiring_confidence}%
              </Fact>
              {job.posted_at && <Fact label="Posted">{formatDate(job.posted_at)}</Fact>}
              <Fact label="First found">{formatDate(job.first_discovered_at)}</Fact>
              {job.last_verified_at && <Fact label="Last checked">{timeAgo(job.last_verified_at)}</Fact>}
              {job.sources.map((s) => (
                <Fact key={`${s.source}-${s.source_url}`} label="Source">
                  {s.source_url ? (
                    <a
                      href={s.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline underline-offset-2"
                    >
                      {SOURCE_NAMES[s.source] ?? humanize(s.source)}
                    </a>
                  ) : (
                    (SOURCE_NAMES[s.source] ?? humanize(s.source))
                  )}
                </Fact>
              ))}
            </dl>
          </section>
          {company && (company.description || company.domain || company.size_range) && (
            <section className="space-y-2 text-sm">
              <h2 className="text-lg font-semibold">{company.name}</h2>
              {company.description && <p>{company.description}</p>}
              {company.size_range && <p className="text-muted-foreground">{company.size_range} employees</p>}
              {company.domain && (
                <a
                  href={`https://${company.domain}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="underline underline-offset-2"
                >
                  {company.domain}
                </a>
              )}
            </section>
          )}
        </aside>
      </div>
    </div>
  );
}
