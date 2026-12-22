"use client";

import Link from "next/link";
import { Bookmark, BookmarkCheck, Eye, EyeOff } from "lucide-react";
import { ScoreGauge } from "@/components/score-gauge";
import { Button } from "@/components/ui/button";
import { useOptimisticToggle } from "@/hooks/use-jobs";
import { formatSalary, humanize, timeAgo } from "@/lib/format";
import type { JobCard } from "@/lib/types";
import { cn } from "@/lib/utils";

export function JobRow({
  job,
  selected = false,
  onOpen,
  actions = true,
}: {
  job: JobCard;
  selected?: boolean;
  /** Return true when the click was handled in place (preview pane), false to follow the link. */
  onOpen?: () => boolean;
  actions?: boolean;
}) {
  const save = useOptimisticToggle("saved", job.saved ? "unsave" : "save");
  const hide = useOptimisticToggle("hidden", job.hidden ? "unhide" : "hide");
  const facts = [
    job.remote_type && humanize(job.remote_type),
    job.employment_type && humanize(job.employment_type),
    formatSalary(job),
    job.confidence_band === "Low" && "Low hiring confidence",
    job.is_stale && "Old listing",
  ].filter(Boolean);

  return (
    <article
      data-job-card
      className={cn(
        "relative flex items-start gap-3.5 rounded-lg px-3 py-3.5 transition-colors has-[a:focus-visible]:ring-2 has-[a:focus-visible]:ring-ring",
        selected
          ? "max-lg:hover:bg-accent/70 lg:bg-card lg:shadow-[0_0_0_1px_var(--border),0_2px_8px_-2px_oklch(0.2_0.03_250/0.14)]"
          : "hover:bg-accent/70",
      )}
    >
      {job.match && <ScoreGauge score={job.match.score} />}
      <div className="min-w-0 flex-1">
        <h3 className="line-clamp-2 text-[0.9375rem] leading-snug font-semibold">
          <Link
            href={`/app/job?id=${job.id}`}
            aria-current={selected || undefined}
            className="outline-none after:absolute after:inset-0"
            onClick={(e) => {
              if (e.metaKey || e.ctrlKey || e.shiftKey) return;
              if (onOpen?.()) e.preventDefault();
            }}
          >
            {job.title}
          </Link>
        </h3>
        <p className="mt-0.5 truncate text-sm text-muted-foreground">
          {[job.company?.name, job.location].filter(Boolean).join(", ")}
        </p>
        <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[0.8125rem]">
          {facts.map((f) => (
            <span key={String(f)}>{f}</span>
          ))}
          <span className="text-muted-foreground">
            {job.posted_at ? timeAgo(job.posted_at) : `Found ${timeAgo(job.first_discovered_at)}`}
          </span>
          {job.application_status && (
            <span className="font-medium text-signal-text">{humanize(job.application_status)}</span>
          )}
        </p>
      </div>
      {actions && (
        <div className="relative z-10 -mr-1 flex flex-col">
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={job.saved ? "Unsave job" : "Save job"}
            onClick={() => save.mutate(job.id)}
          >
            {job.saved ? (
              <BookmarkCheck className="text-signal-text" />
            ) : (
              <Bookmark className="text-muted-foreground" />
            )}
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={job.hidden ? "Unhide job" : "Hide job"}
            onClick={() => hide.mutate(job.id)}
          >
            {job.hidden ? <Eye className="text-muted-foreground" /> : <EyeOff className="text-muted-foreground" />}
          </Button>
        </div>
      )}
    </article>
  );
}
