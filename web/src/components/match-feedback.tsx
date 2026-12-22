"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useJobFeedback } from "@/hooks/use-jobs";
import { api, errorMessage } from "@/lib/api";
import { humanize } from "@/lib/format";
import type { Suggestion } from "@/lib/types";

const REASONS = [
  "wrong_role",
  "too_senior",
  "too_junior",
  "location",
  "skills_mismatch",
  "company",
  "salary",
  "stale_listing",
];

/** Relevance feedback. Suggested preference changes apply only when the user picks one. */
export function MatchFeedback({ jobId }: { jobId: string }) {
  const qc = useQueryClient();
  const feedback = useJobFeedback(jobId);
  const [askReason, setAskReason] = useState(false);
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);

  const send = (rating: "relevant" | "not_relevant", reasons: string[] = []) =>
    feedback.mutate(
      { rating, reasons },
      {
        onSuccess: (r) => {
          setAskReason(false);
          setSuggestions(r.suggestions as unknown as Suggestion[]);
          toast.success("Thanks for the feedback");
        },
        onError: (e) => toast.error(errorMessage(e)),
      },
    );

  const apply = useMutation({
    mutationFn: (s: Suggestion) => api.post("/suggestions/apply", s.changes),
    onSuccess: () => {
      setSuggestions([]);
      qc.invalidateQueries();
      toast.success("Preferences updated");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 text-sm">
        <span className="text-muted-foreground">Relevant?</span>
        <Button
          variant="outline"
          size="icon"
          aria-label="Relevant"
          disabled={feedback.isPending}
          onClick={() => send("relevant")}
        >
          <ThumbsUp className="h-4 w-4" />
        </Button>
        <Button
          variant="outline"
          size="icon"
          aria-label="Not relevant"
          disabled={feedback.isPending}
          onClick={() => setAskReason(!askReason)}
        >
          <ThumbsDown className="h-4 w-4" />
        </Button>
      </div>
      {askReason && (
        <div className="flex flex-wrap gap-1.5">
          {REASONS.map((r) => (
            <Button
              key={r}
              variant="outline"
              size="sm"
              disabled={feedback.isPending}
              onClick={() => send("not_relevant", [r])}
            >
              {humanize(r)}
            </Button>
          ))}
        </div>
      )}
      {suggestions.map((s) => (
        <Button
          key={s.label}
          variant="secondary"
          size="sm"
          className="h-auto w-full whitespace-normal py-1.5"
          disabled={apply.isPending}
          onClick={() => apply.mutate(s)}
        >
          {s.label}
        </Button>
      ))}
    </div>
  );
}
