import type { JobCard } from "./types";

export function timeAgo(date: string | null | undefined, empty = "—"): string {
  if (!date) return empty;
  const mins = Math.max(0, Math.floor((Date.now() - new Date(date).getTime()) / 60000));
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

/** "partially_completed" -> "Partially completed" */
export function humanize(value: string): string {
  const s = value.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function formatDate(date: string | null | undefined): string {
  if (!date) return "—";
  return new Date(date).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function formatSalary(job: JobCard): string | null {
  if (!job.salary_min && !job.salary_max) return null;
  const currency = job.salary_currency ? `${job.salary_currency} ` : ""; // never guess a currency
  const fmt = (n: number) =>
    n >= 1_000_000 ? `${+(n / 1_000_000).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : String(n);
  if (job.salary_min && job.salary_max) return `${currency}${fmt(job.salary_min)}–${fmt(job.salary_max)}`;
  return job.salary_min ? `${currency}${fmt(job.salary_min)}+` : `${currency}up to ${fmt(job.salary_max!)}`;
}

export const SOURCE_NAMES: Record<string, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
  workable: "Workable",
  smartrecruiters: "SmartRecruiters",
  yc: "Y Combinator",
  hn: "Hacker News",
  remotive: "Remotive",
  remoteok: "RemoteOK",
  jobicy: "Jobicy",
  himalayas: "Himalayas",
  wwr: "We Work Remotely",
  workingnomads: "Working Nomads",
  tavily_linkedin: "LinkedIn",
  tavily_indeed: "Indeed",
};
