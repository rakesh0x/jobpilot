export interface User {
  id: string;
  email: string;
  is_admin: boolean;
  created_at: string;
}

export interface AuthResponse {
  token: string;
  expires_at: string;
  user: User;
}

export interface Profile {
  id: string;
  user_id: string;
  full_name: string | null;
  headline: string | null;
  summary: string | null;
  email: string | null;
  phone: string | null;
  location: string | null;
  linkedin_url: string | null;
  github_url: string | null;
  portfolio_url: string | null;
  skills: ProfileItem[];
  experience: ProfileItem[];
  education: ProfileItem[];
  projects: ProfileItem[];
  certifications: ProfileItem[];
  confirmed: boolean;
  version: number;
  updated_at: string;
}

export interface ProfileItem {
  id: string;
  kind: string;
  label: string;
  detail: string | null;
  source: string | null;
  confirmed: boolean;
}

export interface Resume {
  id: string;
  filename: string;
  size: number;
  created_at: string;
}

export interface Settings {
  match_weights: Record<string, number>;
  match_prefs: MatchPrefs;
}

export interface MatchPrefs {
  min_score_to_show: number;
  include_stale: boolean;
  include_unknown_location: boolean;
  excluded_companies: string[];
  excluded_title_keywords: string[];
  boost_title_keywords: string[];
  hide_agencies: boolean;
  max_seniority_gap: number;
  target_roles: string[];
  preferred_locations: string[];
  remote_preference: string;
  employment_types: string[];
  experience_level: string;
  min_salary: number | null;
}

export interface JobCard {
  id: string;
  title: string;
  company_name: string;
  company_id: string | null;
  primary_location: string | null;
  remote_type: string | null;
  employment_type: string | null;
  seniority: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  snippet: string | null;
  posted_at: string | null;
  first_discovered_at: string;
  last_verified_at: string | null;
  is_stale: boolean;
  is_active: boolean;
  source: string;
  apply_url: string | null;
  match: MatchInfo | null;
  confidence_band: string | null;
  hiring_confidence: number | null;
  saved: boolean;
  hidden: boolean;
  application_id: string | null;
  application_status: string | null;
}

export interface MatchInfo {
  score: number;
  components: Record<string, number>;
  explanation: string;
}

export interface JobDetail extends JobCard {
  description_html: string | null;
  description_text: string | null;
  requirements: Record<string, unknown> | null;
  company: CompanyInfo | null;
  sources: JobSource[];
  match_gaps: string[] | null;
}

export interface CompanyInfo {
  id: string;
  name: string;
  domain: string | null;
  logo_url: string | null;
  size: string | null;
  industry: string | null;
  description: string | null;
  is_agency: boolean;
}

export interface JobSource {
  source: string;
  url: string | null;
  last_seen_at: string;
}

export interface JobsResponse {
  items: JobCard[];
  next_cursor: string | null;
}

export interface Application {
  id: string;
  job_id: string;
  job_title: string;
  company_name: string;
  status: string;
  notes: string | null;
  applied_at: string | null;
  follow_up_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApplicationDetail extends Application {
  job: JobCard;
}

export interface ApplicationEvent {
  id: string;
  kind: string;
  detail: string | null;
  created_at: string;
}

export interface Materials {
  resume: string | null;
  cover_letter: string | null;
  answers: string | null;
  updated_at: string | null;
}

export interface Overview {
  total_jobs: number;
  visible_matches: number;
  saved_count: number;
  applied_count: number;
  new_since_last_visit: number;
  sync_status: SyncStatus;
}

export interface SyncStatus {
  last_success_at: string | null;
  sources_ok: number;
  sources_paused: number;
  sources_total: number;
  overdue: boolean;
}

export interface DiscoveryRequest {
  id: string;
  status: string;
  dispatch_status: string | null;
  created_at: string;
  sources: DiscoverySource[];
}

export interface DiscoverySource {
  source: string;
  status: string;
}

export type ApplicationStatus =
  | "interested"
  | "saved"
  | "preparing"
  | "applied"
  | "assessment"
  | "interview"
  | "offer"
  | "rejected"
  | "withdrawn";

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

export interface AdminSource {
  key: string;
  tier: number;
  enabled: boolean;
  paused: boolean;
  paused_reason: string | null;
  interval_minutes: number;
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_count: number | null;
  last_error: string | null;
  consecutive_failures: number;
  config: Record<string, unknown>;
}

export interface AdminSyncRun {
  id: string;
  source: string;
  status: string;
  fetched: number;
  normalized: number;
  upserted: number;
  errors: number;
  started_at: string;
  finished_at: string | null;
  error: string | null;
}

export interface AdminWorkerRun {
  id: string;
  status: string;
  trigger: string;
  tasks_completed: number;
  tasks_failed: number;
  started_at: string;
  finished_at: string | null;
  github_run_url: string | null;
}

export interface AdminTask {
  id: string;
  kind: string;
  payload: Record<string, unknown>;
  status: string;
  priority: number;
  attempts: number;
  max_attempts: number;
  error: string | null;
  created_at: string;
  run_at: string;
}

export interface Budget {
  key: string;
  limit: number;
  used: number;
  period: string;
}

export interface Alert {
  level: string;
  message: string;
  detail: string | null;
}
