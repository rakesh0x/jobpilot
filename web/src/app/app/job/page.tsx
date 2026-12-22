"use client";

import { Suspense } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { useMutation } from "@tanstack/react-query";
import {
  ArrowLeft,
  Bookmark,
  BookmarkCheck,
  ExternalLink,
  FileText,
  Calendar,
  Eye,
  CheckCircle2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { ScoreRing } from "@/components/score-ring";
import { useJob, useOptimisticToggle } from "@/hooks/use-jobs";
import { api, errorMessage } from "@/lib/api";
import type { Application, MatchComponent, MatchExplanation } from "@/lib/types";
import { humanize, timeAgo } from "@/lib/format";
import { MatchFeedback } from "@/components/match-feedback";
import DOMPurify from "dompurify";
import { toast } from "sonner";

function formatDate(dateStr: string | null): string {
  if (!dateStr) return "—";
  return new Date(dateStr).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function ExplanationList({ title, items, tone = "" }: { title: string; items?: string[]; tone?: string }) {
  if (!items?.length) return null;
  return (
    <div>
      <p className="text-xs font-medium text-muted-foreground mb-1">{title}</p>
      <ul className={`text-sm space-y-1 ${tone}`}>
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

function JobDetailContent() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const id = searchParams.get("id");
  const { data: job, isLoading } = useJob(id);
  const saveMut = useOptimisticToggle(
    "saved",
    job?.saved ? "unsave" : "save",
  );

  const prepare = useMutation({
    mutationFn: async () => {
      const app = await api.post<Application>("/applications", {
        job_id: id,
        status: "interested",
      });
      return app;
    },
    onSuccess: (app) => {
      router.push(`/app/application?id=${app.id}`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const applyClicked = useMutation({
    mutationFn: (appId: string) =>
      api.post(`/applications/${appId}/apply-link-opened`),
  });

  if (isLoading) {
    return (
      <div className="max-w-4xl mx-auto p-4 space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-4 w-48" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  if (!job) {
    return (
      <div className="max-w-4xl mx-auto p-4 text-center py-20">
        <p className="text-muted-foreground">Job not found</p>
        <Button variant="link" onClick={() => router.push("/app/jobs")}>
          Back to jobs
        </Button>
      </div>
    );
  }

  const explanation = (job.match?.explanation ?? {}) as MatchExplanation;
  const components = (job.match?.components ?? {}) as unknown as Record<string, MatchComponent>;
  const company = job.company_detail;

  const handleApply = () => {
    if (job.apply_url) {
      window.open(job.apply_url, "_blank", "noopener");
      if (job.application_id) {
        applyClicked.mutate(job.application_id);
      }
    }
  };

  return (
    <div className="max-w-4xl mx-auto p-4 pb-20">
      {/* Back + header */}
      <Button
        variant="ghost"
        size="sm"
        onClick={() => router.push("/app/jobs")}
        className="mb-4"
      >
        <ArrowLeft className="h-4 w-4 mr-1" />
        Back to jobs
      </Button>

      <div className="flex flex-col sm:flex-row sm:items-start gap-4 mb-6">
        <div className="flex-1">
          <h1 className="text-2xl font-bold">{job.title}</h1>
          <p className="text-lg text-muted-foreground">{job.company?.name}</p>
          <div className="flex flex-wrap gap-1.5 mt-2">
            {job.location && (
              <Badge variant="secondary">{job.location}</Badge>
            )}
            {job.remote_type && (
              <Badge variant="outline" className="capitalize">
                {job.remote_type}
              </Badge>
            )}
            {job.employment_type && (
              <Badge variant="outline" className="capitalize">
                {humanize(job.employment_type)}
              </Badge>
            )}
            {job.experience_level && (
              <Badge variant="outline" className="capitalize">
                {job.experience_level}
              </Badge>
            )}
            {job.is_stale && <Badge variant="destructive">Old listing</Badge>}
            {!job.is_active && <Badge variant="destructive">No longer listed</Badge>}
          </div>
        </div>
        <div className="flex gap-2 shrink-0">
          <Button
            variant="outline"
            size="icon"
            aria-label={job.saved ? "Unsave job" : "Save job"}
            onClick={() => saveMut.mutate(job.id)}
          >
            {job.saved ? (
              <BookmarkCheck className="h-4 w-4 text-primary" />
            ) : (
              <Bookmark className="h-4 w-4" />
            )}
          </Button>
          <Button
            variant="outline"
            onClick={() => prepare.mutate()}
            disabled={prepare.isPending}
          >
            <FileText className="h-4 w-4 mr-2" />
            Prepare
          </Button>
          {job.apply_url && (
            <Button onClick={handleApply}>
              <ExternalLink className="h-4 w-4 mr-2" />
              Apply
            </Button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Main content */}
        <div className="lg:col-span-2 space-y-6">
          {/* Description */}
          {(job.description_html || job.description) && (
            <Card>
              <CardHeader>
                <CardTitle>Description</CardTitle>
              </CardHeader>
              <CardContent>
                {job.description_html ? (
                  <div
                    className="rich-text"
                    dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(job.description_html) }}
                  />
                ) : (
                  <p className="whitespace-pre-line text-sm">{job.description}</p>
                )}
              </CardContent>
            </Card>
          )}

          {/* Requirements */}
          {job.requirements && Object.keys(job.requirements).length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>Requirements</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {(() => {
                  const req = job.requirements as Record<string, unknown>;
                  const required = Array.isArray(req.required_skills) ? req.required_skills as string[] : [];
                  const nice = Array.isArray(req.nice_skills) ? req.nice_skills as string[] : [];
                  return (
                    <>
                      {required.length > 0 && (
                        <div>
                          <p className="text-sm font-medium mb-1">Required Skills</p>
                          <div className="flex flex-wrap gap-1">
                            {required.map((s) => (
                              <Badge key={s} variant="secondary">{s}</Badge>
                            ))}
                          </div>
                        </div>
                      )}
                      {nice.length > 0 && (
                        <div>
                          <p className="text-sm font-medium mb-1">Nice to Have</p>
                          <div className="flex flex-wrap gap-1">
                            {nice.map((s) => (
                              <Badge key={s} variant="outline">{s}</Badge>
                            ))}
                          </div>
                        </div>
                      )}
                      {req.min_years != null && (
                        <p className="text-sm">
                          <span className="font-medium">Experience: </span>
                          {String(req.min_years)}+ years
                        </p>
                      )}
                      {req.education != null && (
                        <p className="text-sm">
                          <span className="font-medium">Education: </span>
                          {humanize(String(req.education))}
                        </p>
                      )}
                    </>
                  );
                })()}
              </CardContent>
            </Card>
          )}
        </div>

        {/* Sidebar */}
        <div className="space-y-6">
          {/* Match */}
          {job.match && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  Match
                  <ScoreRing score={Math.round(job.match.score)} size={36} />
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <ExplanationList title="Why it matches" items={explanation.why} />
                <ExplanationList title="Gaps" items={explanation.gaps} tone="text-orange-600 dark:text-orange-400" />
                <ExplanationList title="Excluded because" items={explanation.exclusions} tone="text-destructive" />
                <Separator />
                <div className="space-y-1">
                  <p className="text-xs font-medium text-muted-foreground">Score breakdown</p>
                  {Object.entries(components).map(([key, c]) => (
                    <div key={key} className="flex justify-between text-sm">
                      <span>{humanize(key)}</span>
                      <span className="tabular-nums">
                        {c.score}
                        <span className="text-xs text-muted-foreground"> × {c.weight}%</span>
                      </span>
                    </div>
                  ))}
                </div>
                <Separator />
                <MatchFeedback jobId={job.id} />
              </CardContent>
            </Card>
          )}

          {/* Hiring confidence */}
          {(
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Hiring confidence</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center gap-2">
                  <span className="text-2xl font-bold">
                    {job.hiring_confidence}%
                  </span>
                  {job.confidence_band && (
                    <Badge variant="outline">{job.confidence_band}</Badge>
                  )}
                </div>
              </CardContent>
            </Card>
          )}

          {/* Company */}
          {company && (
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Company</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <p className="font-medium">{company.name}</p>
                                {company.size_range && (
                  <p className="text-sm text-muted-foreground">
                    {company.size_range} employees
                  </p>
                )}
                {company.description && (
                  <p className="text-sm">{company.description}</p>
                )}
                {company.domain && (
                  <a
                    href={`https://${company.domain}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-sm text-primary hover:underline"
                  >
                    {company.domain}
                  </a>
                )}
              </CardContent>
            </Card>
          )}

          {/* Freshness Timeline */}
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">Timeline</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="space-y-2 text-sm">
                {job.posted_at && (
                  <div className="flex items-center gap-2">
                    <Calendar className="h-3.5 w-3.5 text-muted-foreground" />
                    <span>Posted {formatDate(job.posted_at)}</span>
                  </div>
                )}
                <div className="flex items-center gap-2">
                  <Eye className="h-3.5 w-3.5 text-muted-foreground" />
                  <span>
                    Discovered {formatDate(job.first_discovered_at)}
                  </span>
                </div>
                {job.last_verified_at && (
                  <div className="flex items-center gap-2">
                    <CheckCircle2 className="h-3.5 w-3.5 text-muted-foreground" />
                    <span>Verified {timeAgo(job.last_verified_at)}</span>
                  </div>
                )}
              </div>
            </CardContent>
          </Card>

          {/* Sources */}
          {job.sources.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Sources</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-2">
                  {job.sources.map((s, i) => (
                    <div
                      key={i}
                      className="flex items-center justify-between text-sm"
                    >
                      <div className="flex items-center gap-2">
                        <Badge variant="outline" className="text-xs">
                          {s.source}
                        </Badge>
                        {s.source_url && (
                          <a
                            href={s.source_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-primary hover:underline truncate max-w-[150px]"
                          >
                            Link
                          </a>
                        )}
                      </div>
                      <span className="text-xs text-muted-foreground">
                        {timeAgo(s.last_seen_at)}
                      </span>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

export default function JobDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="max-w-4xl mx-auto p-4 space-y-4">
          <Skeleton className="h-8 w-64" />
          <Skeleton className="h-4 w-48" />
          <Skeleton className="h-96 w-full" />
        </div>
      }
    >
      <JobDetailContent />
    </Suspense>
  );
}
