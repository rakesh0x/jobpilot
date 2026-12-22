import { ScoreBreakdown } from "@/components/score-breakdown";

/** A made-up job shown to visitors, and labelled as one. Uses the same component as the app. */
export function ExampleMatch() {
  return (
    <figure className="rounded-xl border bg-card p-6 text-card-foreground shadow-[0_24px_60px_-24px_oklch(0.2_0.05_254/0.45)]">
      <figcaption className="mb-5">
        <p className="text-xs text-muted-foreground">Example</p>
        <p className="text-xl font-bold [font-stretch:112%]">Backend Engineer, Payments</p>
        <p className="text-sm text-muted-foreground">Remote, full-time</p>
      </figcaption>
      <ScoreBreakdown
        score={84}
        components={{
          skills: { score: 80, weight: 30 },
          role: { score: 100, weight: 25 },
          experience: { score: 90, weight: 15 },
          location: { score: 100, weight: 10 },
          education_projects: { score: 60, weight: 10 },
          employment_salary: { score: 50, weight: 10 },
        }}
        explanation={{
          why: ["Python, PostgreSQL and FastAPI match required skills", "Remote, which you accept"],
          gaps: ["Kubernetes is required and not on your profile"],
        }}
      />
    </figure>
  );
}
