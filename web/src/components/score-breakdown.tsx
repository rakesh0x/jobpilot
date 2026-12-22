import { Check, CircleHelp, Minus, X } from "lucide-react";
import { matchLabel, ScoreGauge } from "@/components/score-gauge";
import type { MatchComponent, MatchExplanation } from "@/lib/types";

const LABELS: Record<string, string> = {
  skills: "Skills",
  role: "Role",
  experience: "Experience",
  location: "Location",
  education_projects: "Education, projects",
  employment_salary: "Type, salary",
};

function Reasons({
  title,
  items,
  icon: Icon,
  tone,
}: {
  title: string;
  items?: string[];
  icon: typeof Check;
  tone: string;
}) {
  if (!items?.length) return null;
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold">{title}</h3>
      <ul className="space-y-1.5 text-sm">
        {items.map((item) => (
          <li key={item} className="flex gap-2">
            <Icon className={`mt-0.5 size-4 shrink-0 ${tone}`} aria-hidden />
            <span>{item}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Track length is the weight, fill is the score, so filled area is what each part added. */
export function ScoreBreakdown({
  score,
  components,
  explanation,
}: {
  score: number;
  components: Record<string, MatchComponent>;
  explanation: MatchExplanation;
}) {
  const rows = Object.entries(components).sort(([, a], [, b]) => b.weight - a.weight);
  // The scorer reports missing facts as "neutral"; they are not reasons for a match.
  const isNeutral = (reason: string) => /neutral/i.test(reason);
  const why = explanation.why?.filter((r) => !isNeutral(r));
  const unknown = explanation.why?.filter(isNeutral).map((r) => r.replace(/\s*\([^)]*neutral[^)]*\)/i, ""));
  const longest = Math.max(1, ...rows.map(([, c]) => c.weight));
  return (
    <div className="@container space-y-6">
      <div className="flex flex-col gap-5 @md:flex-row @md:items-center @md:gap-7">
        <div className="flex items-center gap-4 @md:flex-col @md:gap-1">
          <ScoreGauge score={score} size={92} />
          <p className="text-sm font-semibold">{matchLabel(score)}</p>
        </div>
        <div className="min-w-0 flex-1">
          <h3 className="sr-only">Score breakdown</h3>
          <dl className="space-y-2">
            {rows.map(([key, c]) => (
              <div key={key} className="grid grid-cols-[8.5rem_1fr_2rem] items-center gap-3 text-sm">
                <dt className="truncate text-muted-foreground">{LABELS[key] ?? key}</dt>
                <div className="h-2 rounded-full bg-foreground/10" style={{ width: `${(c.weight / longest) * 100}%` }}>
                  <div
                    className={`h-full rounded-full ${c.score >= 70 ? "bg-signal" : "bg-muted-foreground"}`}
                    style={{ width: `${c.score}%` }}
                  />
                </div>
                <dd className="text-right font-mono text-xs" title={`Counts for ${c.weight}% of the score`}>
                  {c.score}
                </dd>
              </div>
            ))}
          </dl>
          <p className="mt-3 text-xs text-muted-foreground">
            Longer bars count for more. Change the weights in Settings.
          </p>
        </div>
      </div>
      <div className="grid gap-6 @lg:grid-cols-2">
        <Reasons title="Why it matches" items={why} icon={Check} tone="text-positive" />
        <Reasons title="Gaps" items={explanation.gaps} icon={Minus} tone="text-signal-text" />
        <Reasons title="Not enough information" items={unknown} icon={CircleHelp} tone="text-muted-foreground" />
        <Reasons title="Excluded because" items={explanation.exclusions} icon={X} tone="text-destructive" />
      </div>
    </div>
  );
}
