const SWEEP = 250; // degrees of arc, opening at the bottom like an instrument dial
const START = 90 + (360 - SWEEP) / 2;

function point(deg: number, r: number) {
  const rad = (deg * Math.PI) / 180;
  return `${(50 + r * Math.cos(rad)).toFixed(2)} ${(50 + r * Math.sin(rad)).toFixed(2)}`;
}

function arc(from: number, to: number, r: number) {
  return `M ${point(from, r)} A ${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${point(to, r)}`;
}

export function matchLabel(score: number) {
  return score >= 70 ? "Strong match" : score >= 40 ? "Partial match" : "Weak match";
}

/** Match score as a dial. Only strong matches take the signal colour, so they stand out in a list. */
export function ScoreGauge({ score, size = 44 }: { score: number; size?: number }) {
  const value = Math.max(0, Math.min(100, Math.round(score)));
  const end = START + (SWEEP * value) / 100;
  return (
    <svg
      viewBox="0 0 100 92"
      width={size}
      height={size * 0.92}
      className="shrink-0"
      role="img"
      aria-label={`${value}% match`}
    >
      <path
        d={arc(START, START + SWEEP, 43)}
        fill="none"
        strokeWidth={9}
        className="stroke-foreground/12"
        strokeLinecap="round"
      />
      {value > 0 && (
        <path
          d={arc(START, end, 43)}
          fill="none"
          strokeWidth={9}
          strokeLinecap="round"
          className={value >= 70 ? "stroke-signal" : "stroke-muted-foreground"}
        />
      )}
      <text
        x="50"
        y="53"
        textAnchor="middle"
        dominantBaseline="central"
        className="fill-foreground font-mono text-[31px] font-bold tracking-tighter"
      >
        {value}
      </text>
    </svg>
  );
}
