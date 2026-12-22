// Every API shape comes from api-types.ts, generated from the API's OpenAPI schema.
// After changing an API schema run `make openapi`; do not hand-write response types here.
import type { components } from "./api-types";

type S = components["schemas"];

// The schema marks fields with defaults as optional, but responses always include them.
type Full<T> = T extends (infer U)[]
  ? Full<U>[]
  : T extends object
    ? { [K in keyof T]-?: Full<Exclude<T[K], undefined>> }
    : T;

export type User = Full<S["UserOut"]>;
export type AuthResponse = Full<S["TokenOut"]>;
export type Profile = Full<S["ProfileOut"]>;
export type ProfileUpdate = S["ProfileUpdate"];
export type Resume = Full<S["ResumeOut"]>;
export type ProfileImport = Full<S["ProfileImportOut"]>;
export type Settings = Full<S["SettingsOut"]>;
export type MatchPrefs = Full<S["MatchPrefs"]>;
export type MatchWeights = Full<S["MatchWeights"]>;
export type JobCard = Full<S["JobCardOut"]>;
export type JobDetail = Full<S["JobDetailOut"]>;
export type JobsResponse = Full<S["FeedOut"]>;
export type FeedbackIn = S["FeedbackIn"];
export type FeedbackResponse = Full<S["FeedbackOut"]>;
export type Application = Full<S["ApplicationOut"]>;
export type ApplicationUpdate = S["ApplicationUpdate"];
export type ApplicationStatus = NonNullable<ApplicationUpdate["status"]>;
export type ApplicationEvent = Full<S["EventOut"]>;
export type Material = Full<S["MaterialOut"]>;
export type MaterialSave = S["MaterialSaveIn"];
export type Overview = Full<S["OverviewOut"]>;
export type DiscoveryRequest = Full<S["DiscoveryOut"]>;
export type DiscoveryStart = Full<S["StartDiscoveryOut"]>;
export type AdminSource = Full<S["AdminSourceOut"]>;
export type AdminSyncRun = Full<S["SyncRunOut"]>;
export type AdminWorkerRun = Full<S["WorkerRunOut"]>;
export type AdminTask = Full<S["TaskOut"]>;
export type AdminTasks = Full<S["TasksOut"]>;
export type AdminBudgets = Full<S["BudgetsOut"]>;
export type AdminAlerts = Full<S["AdminAlertsOut"]>;

/** Free-form dicts in the API schema; shapes match app/matching/scorer.py and app/discovery/router.py. */
export interface MatchExplanation {
  why?: string[];
  gaps?: string[];
  exclusions?: string[];
}
export interface MatchComponent {
  score: number;
  weight: number;
}
export interface FollowUp {
  application_id: string;
  job_title: string;
  next_follow_up_at: string | null;
  overdue: boolean;
}
export interface Suggestion {
  label: string;
  changes: Record<string, unknown>;
}

export const APPLICATION_STATUSES: ApplicationStatus[] = [
  "interested",
  "saved",
  "preparing",
  "applied",
  "assessment",
  "interview",
  "offer",
  "rejected",
  "withdrawn",
];

type Option<T> = { value: T; label: string };

export const REMOTE_OPTIONS: Option<NonNullable<Profile["remote_pref"]>>[] = [
  { value: "any", label: "Any" },
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-site" },
];

export const LEVEL_OPTIONS: Option<NonNullable<Profile["experience_level"]>>[] = [
  { value: "intern", label: "Intern" },
  { value: "entry", label: "Entry" },
  { value: "mid", label: "Mid" },
  { value: "senior", label: "Senior" },
  { value: "lead", label: "Lead" },
];

export const EMPLOYMENT_OPTIONS: Option<string>[] = [
  { value: "full_time", label: "Full-time" },
  { value: "part_time", label: "Part-time" },
  { value: "contract", label: "Contract" },
  { value: "internship", label: "Internship" },
];
