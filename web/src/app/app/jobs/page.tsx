"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Search,
  SlidersHorizontal,
  Bookmark,
  BookmarkCheck,
  EyeOff,
  Eye,
  ExternalLink,
  FileText,
  RefreshCw,
  Loader2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { SimpleSelect } from "@/components/simple-select";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { Separator } from "@/components/ui/separator";
import { ScoreRing } from "@/components/score-ring";
import { useJobs, useOptimisticToggle } from "@/hooks/use-jobs";
import { api, errorMessage } from "@/lib/api";
import {
  EMPLOYMENT_OPTIONS,
  LEVEL_OPTIONS,
  REMOTE_OPTIONS,
  type DiscoveryRequest,
  type DiscoveryStart,
  type JobCard,
} from "@/lib/types";
import { humanize, timeAgo } from "@/lib/format";
import { toast } from "sonner";

function formatSalary(job: JobCard): string | null {
  if (!job.salary_min && !job.salary_max) return null;
  const cur = job.salary_currency ? `${job.salary_currency} ` : ""; // never guess a currency
  const fmt = (n: number) => {
    if (n >= 1000) return `${Math.round(n / 1000)}k`;
    return String(n);
  };
  if (job.salary_min && job.salary_max)
    return `${cur}${fmt(job.salary_min)}–${fmt(job.salary_max)}`;
  if (job.salary_min) return `${cur}${fmt(job.salary_min)}+`;
  return `${cur}up to ${fmt(job.salary_max!)}`;
}

const DISCOVERY_STATUS_COLORS: Record<string, string> = {
  queued: "bg-yellow-500/10 text-yellow-700 dark:text-yellow-400",
  running: "bg-blue-500/10 text-blue-700 dark:text-blue-400",
  completed: "bg-green-500/10 text-green-700 dark:text-green-400",
  partially_completed: "bg-orange-500/10 text-orange-700 dark:text-orange-400",
  failed: "bg-red-500/10 text-red-700 dark:text-red-400",
};

interface Filters {
  q: string;
  skills: string;
  location: string;
  remote: string;
  type: string;
  level: string;
  source: string;
  min_score: number;
  posted_within: string;
  include_stale: boolean;
  sort: string;
  saved: boolean;
  hidden: boolean;
}

const defaultFilters: Filters = {
  q: "",
  skills: "",
  location: "",
  remote: "",
  type: "",
  level: "",
  source: "",
  min_score: 0,
  posted_within: "",
  include_stale: false,
  sort: "best_fit",
  saved: false,
  hidden: false,
};

const ANY = { value: "any", label: "Any" };
const SORT_OPTIONS = [
  { value: "best_fit", label: "Best fit" },
  { value: "newest", label: "Newest" },
  { value: "confidence", label: "Hiring confidence" },
];
const POSTED_OPTIONS = [
  { value: "any", label: "Any time" },
  { value: "7", label: "7 days" },
  { value: "14", label: "14 days" },
  { value: "30", label: "30 days" },
];
const SOURCE_NAMES: Record<string, string> = {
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
const SOURCE_OPTIONS = [ANY, ...Object.entries(SOURCE_NAMES).map(([value, label]) => ({ value, label }))];

function FilterPanel({
  filters,
  onChange,
}: {
  filters: Filters;
  onChange: (f: Filters) => void;
}) {
  const set = <K extends keyof Filters>(key: K, val: Filters[K]) =>
    onChange({ ...filters, [key]: val });

  return (
    <div className="space-y-4 py-2">
      <div>
        <Label className="text-xs font-medium">Search</Label>
        <div className="relative mt-1">
          <Search className="absolute left-2 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input
            placeholder="Search jobs..."
            value={filters.q}
            onChange={(e) => set("q", e.target.value)}
            className="pl-8"
          />
        </div>
      </div>
      <div>
        <Label className="text-xs font-medium">Skills</Label>
        <Input
          placeholder="e.g. Python, React"
          value={filters.skills}
          onChange={(e) => set("skills", e.target.value)}
          className="mt-1"
        />
      </div>
      <div>
        <Label className="text-xs font-medium">Location</Label>
        <Input
          placeholder="e.g. San Francisco"
          value={filters.location}
          onChange={(e) => set("location", e.target.value)}
          className="mt-1"
        />
      </div>
      <div>
        <Label className="text-xs font-medium">Remote</Label>
        <SimpleSelect
          label="Remote"
          className="mt-1 w-full"
          value={filters.remote || "any"}
          onChange={(v: string) => set("remote", v)}
          options={[ANY, ...REMOTE_OPTIONS.filter((o) => o.value !== "any")]}
        />
      </div>
      <div>
        <Label className="text-xs font-medium">Employment Type</Label>
        <SimpleSelect
          label="Type"
          className="mt-1 w-full"
          value={filters.type || "any"}
          onChange={(v: string) => set("type", v)}
          options={[ANY, ...EMPLOYMENT_OPTIONS]}
        />
      </div>
      <div>
        <Label className="text-xs font-medium">Level</Label>
        <SimpleSelect
          label="Level"
          className="mt-1 w-full"
          value={filters.level || "any"}
          onChange={(v: string) => set("level", v)}
          options={[ANY, ...LEVEL_OPTIONS]}
        />
      </div>
      <div>
        <Label className="text-xs font-medium">Source</Label>
        <SimpleSelect
          label="Source"
          className="mt-1 w-full"
          value={filters.source || "any"}
          onChange={(v: string) => set("source", v)}
          options={SOURCE_OPTIONS}
        />
      </div>
      <div>
        <Label className="text-xs font-medium">
          Min score: {filters.min_score || "your default"}
        </Label>
        <Slider
          value={filters.min_score}
          onValueChange={(v) => set("min_score", typeof v === "number" ? v : (v as readonly number[])[0])}
          min={0}
          max={100}
          step={5}
          className="mt-2"
        />
      </div>
      <div>
        <Label className="text-xs font-medium">Posted within</Label>
        <SimpleSelect
          label="Posted within"
          className="mt-1 w-full"
          value={filters.posted_within || "any"}
          onChange={(v: string) => set("posted_within", v)}
          options={POSTED_OPTIONS}
        />
      </div>
      <div>
        <Label className="text-xs font-medium">Sort</Label>
        <SimpleSelect
          label="Sort"
          className="mt-1 w-full"
          value={filters.sort}
          onChange={(v: string) => set("sort", v)}
          options={SORT_OPTIONS}
        />
      </div>
      <Separator />
      <div className="flex items-center justify-between">
        <Label className="text-xs font-medium">Include old listings</Label>
        <Switch
          checked={filters.include_stale}
          onCheckedChange={(v) => set("include_stale", v)}
        />
      </div>
      <Separator />
      <div className="space-y-2">
        <Label className="text-xs font-medium">Quick filters</Label>
        <div className="flex gap-2">
          <Button
            variant={filters.saved ? "default" : "outline"}
            size="sm"
            onClick={() => set("saved", !filters.saved)}
          >
            <BookmarkCheck className="h-3.5 w-3.5 mr-1" />
            Saved
          </Button>
          <Button
            variant={filters.hidden ? "default" : "outline"}
            size="sm"
            onClick={() => set("hidden", !filters.hidden)}
          >
            <EyeOff className="h-3.5 w-3.5 mr-1" />
            Hidden
          </Button>
        </div>
      </div>
    </div>
  );
}

function JobCardItem({
  job,
  selected,
  onSelect,
}: {
  job: JobCard;
  selected: boolean;
  onSelect: () => void;
}) {
  const saveMut = useOptimisticToggle("saved", job.saved ? "unsave" : "save");
  const hideMut = useOptimisticToggle("hidden", job.hidden ? "unhide" : "hide");
  const salary = formatSalary(job);
  const freshness = job.posted_at
    ? `posted ${timeAgo(job.posted_at)}`
    : `found ${timeAgo(job.first_discovered_at)}`;

  return (
    <Card
      className={`p-4 cursor-pointer transition-colors hover:bg-accent/50 ${
        selected ? "ring-2 ring-primary" : ""
      } ${job.is_stale ? "opacity-70" : ""}`}
      onClick={onSelect}
      tabIndex={0}
    >
      <div className="flex gap-3">
        {job.match && (
          <ScoreRing score={Math.round(job.match.score)} />
        )}
        <div className="flex-1 min-w-0">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="font-semibold text-sm truncate">
                <Link href={`/app/job?id=${job.id}`} className="hover:underline">
                  {job.title}
                </Link>
              </h3>
              <p className="text-sm text-muted-foreground truncate">
                {job.company?.name}
              </p>
            </div>
            <div className="flex shrink-0 gap-1">
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                aria-label={job.saved ? "Unsave job" : "Save job"}
                onClick={(e) => {
                  e.stopPropagation();
                  saveMut.mutate(job.id);
                }}
              >
                {job.saved ? (
                  <BookmarkCheck className="h-4 w-4 text-primary" />
                ) : (
                  <Bookmark className="h-4 w-4" />
                )}
              </Button>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                aria-label={job.hidden ? "Unhide job" : "Hide job"}
                onClick={(e) => {
                  e.stopPropagation();
                  hideMut.mutate(job.id);
                }}
              >
                {job.hidden ? (
                  <Eye className="h-4 w-4" />
                ) : (
                  <EyeOff className="h-4 w-4" />
                )}
              </Button>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
            {job.location && (
              <Badge variant="secondary" className="text-xs">
                {job.location}
              </Badge>
            )}
            {job.remote_type && (
              <Badge variant="outline" className="text-xs capitalize">
                {humanize(job.remote_type)}
              </Badge>
            )}
            {job.employment_type && (
              <Badge variant="outline" className="text-xs capitalize">
                {humanize(job.employment_type)}
              </Badge>
            )}
            {salary && (
              <Badge variant="secondary" className="text-xs">
                {salary}
              </Badge>
            )}
            {job.is_stale && (
              <Badge variant="destructive" className="text-xs">
                Old listing
              </Badge>
            )}
            {job.confidence_band && (
              <Badge
                variant="outline"
                className="text-xs"
              >
                {job.confidence_band} confidence
              </Badge>
            )}
          </div>
          {job.snippet && (
            <p className="text-xs text-muted-foreground mt-1.5 line-clamp-2">
              {job.snippet}
            </p>
          )}
          <div className="flex items-center gap-2 mt-2">
            <span className="text-xs text-muted-foreground">{freshness}</span>
            <Badge variant="outline" className="text-[10px] px-1.5 py-0">
              {SOURCE_NAMES[job.source] ?? humanize(job.source)}
            </Badge>
          </div>
          <div className="flex gap-1 mt-2">
            <Link
              href={`/app/application?job_id=${job.id}`}
              onClick={(e) => e.stopPropagation()}
            >
              <Button variant="outline" size="sm" className="h-7 text-xs">
                <FileText className="h-3 w-3 mr-1" />
                Prepare
              </Button>
            </Link>
            {job.apply_url && (
              <a
                href={job.apply_url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => e.stopPropagation()}
              >
                <Button variant="outline" size="sm" className="h-7 text-xs">
                  <ExternalLink className="h-3 w-3 mr-1" />
                  Apply
                </Button>
              </a>
            )}
          </div>
        </div>
      </div>
    </Card>
  );
}

export default function DiscoverPage() {
  return (
    <Suspense>
      <Discover />
    </Suspense>
  );
}

function Discover() {
  const params = useSearchParams();
  const router = useRouter();
  const [filters, setFilters] = useState<Filters>({
    ...defaultFilters,
    saved: params.get("saved") === "true",
    sort: params.get("sort") ?? defaultFilters.sort,
  });
  const [selectedIdx, setSelectedIdx] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);
  const sentinelRef = useRef<HTMLDivElement>(null);
  const qc = useQueryClient();

  const apiFilters = useMemo(() => {
    const f: Record<string, string | number | boolean | undefined> = {};
    if (filters.q) f.q = filters.q;
    if (filters.skills) f.skills = filters.skills;
    if (filters.location) f.location = filters.location;
    if (filters.remote && filters.remote !== "any") f.remote = filters.remote;
    if (filters.type && filters.type !== "any") f.type = filters.type;
    if (filters.level && filters.level !== "any") f.level = filters.level;
    if (filters.source && filters.source !== "any") f.source = filters.source;
    if (filters.min_score > 0) f.min_score = filters.min_score;
    if (filters.posted_within && filters.posted_within !== "any")
      f.posted_within = Number(filters.posted_within);
    if (filters.include_stale) f.include_stale = true;
    if (filters.sort !== "best_fit") f.sort = filters.sort;
    if (filters.saved) f.saved = true;
    if (filters.hidden) f.hidden = true;
    return f;
  }, [filters]);

  const { data, isLoading, isError, refetch, fetchNextPage, hasNextPage, isFetchingNextPage } =
    useJobs(apiFilters);

  const allJobs = useMemo(
    () => data?.pages.flatMap((p) => p.items) ?? [],
    [data],
  );

  // Infinite scroll
  useEffect(() => {
    const el = sentinelRef.current;
    if (!el) return;
    const obs = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting && hasNextPage && !isFetchingNextPage) {
          fetchNextPage();
        }
      },
      { threshold: 0.1 },
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);

  // Keyboard shortcuts
  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      const tag = (e.target as HTMLElement).tagName;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      // Enter on a focused link or button must keep its own meaning.
      if (e.key === "Enter" && (tag === "A" || tag === "BUTTON")) return;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;

      if (e.key === "j") {
        e.preventDefault();
        setSelectedIdx((i) => Math.min(i + 1, allJobs.length - 1));
      } else if (e.key === "k") {
        e.preventDefault();
        setSelectedIdx((i) => Math.max(i - 1, 0));
      } else if (e.key === "s" && allJobs[selectedIdx]) {
        e.preventDefault();
        const job = allJobs[selectedIdx];
        api.post(`/jobs/${job.id}/${job.saved ? "unsave" : "save"}`).then(() =>
          qc.invalidateQueries({ queryKey: ["jobs"] }),
        );
      } else if (e.key === "h" && allJobs[selectedIdx]) {
        e.preventDefault();
        const job = allJobs[selectedIdx];
        if (job.hidden) {
          api.post(`/jobs/${job.id}/unhide`).then(() =>
            qc.invalidateQueries({ queryKey: ["jobs"] }),
          );
        } else {
          api.post(`/jobs/${job.id}/hide`, { reasons: [] }).then(() =>
            qc.invalidateQueries({ queryKey: ["jobs"] }),
          );
        }
      } else if (e.key === "Enter" && allJobs[selectedIdx]) {
        e.preventDefault();
        router.push(`/app/job?id=${allJobs[selectedIdx].id}`);
      }
    }
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [allJobs, selectedIdx, qc, router]);

  // Scroll selected card into view
  useEffect(() => {
    const container = listRef.current;
    if (!container) return;
    const cards = container.querySelectorAll("[data-job-card]");
    cards[selectedIdx]?.scrollIntoView({ block: "nearest" });
  }, [selectedIdx]);

  // Discovery status
  const { data: discovery } = useQuery({
    queryKey: ["discovery-latest"],
    queryFn: () =>
      api.get<DiscoveryRequest | null>("/discovery/latest").catch(() => null),
    refetchInterval: (query) => {
      const d = query.state.data;
      if (d && (d.status === "queued" || d.status === "running")) return 5000;
      return false;
    },
  });

  const startDiscovery = useMutation({
    mutationFn: () => api.post<DiscoveryStart>("/discovery/start"),
    onSuccess: ({ request }) => {
      qc.invalidateQueries({ queryKey: ["discovery-latest"] });
      toast.success(request.message ?? "Discovery started", { description: request.next_run_hint ?? undefined });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const handleFiltersChange = useCallback((f: Filters) => {
    setFilters(f);
    setSelectedIdx(0);
  }, []);

  return (
    <div className="flex h-[calc(100dvh-7.5rem)] md:h-dvh">
      {/* Desktop sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 overflow-y-auto border-r p-4">
        <h2 className="font-semibold text-sm mb-2">Filters</h2>
        <FilterPanel filters={filters} onChange={handleFiltersChange} />
      </aside>

      {/* Main content */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Header */}
        <div className="flex items-center gap-2 px-4 py-3 border-b shrink-0">
          {/* Mobile filter button */}
          <Sheet>
            <SheetTrigger
              aria-label="Filters"
              className="lg:hidden inline-flex items-center justify-center h-8 w-8 rounded-lg border border-border bg-background hover:bg-muted"
            >
              <SlidersHorizontal className="h-4 w-4" />
            </SheetTrigger>
            <SheetContent side="left" className="w-72 overflow-y-auto">
              <SheetHeader>
                <SheetTitle>Filters</SheetTitle>
              </SheetHeader>
              <FilterPanel filters={filters} onChange={handleFiltersChange} />
            </SheetContent>
          </Sheet>

          <h1 className="font-semibold">Discover</h1>

          <div className="ml-auto flex items-center gap-2">
            {discovery && (
              <Badge
                className={`text-xs ${DISCOVERY_STATUS_COLORS[discovery.status] ?? ""}`}
                variant="secondary"
              >
                {humanize(discovery.status)}
              </Badge>
            )}
            <Button
              size="sm"
              onClick={() => startDiscovery.mutate()}
              disabled={startDiscovery.isPending}
            >
              {startDiscovery.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin mr-1" />
              ) : (
                <RefreshCw className="h-4 w-4 mr-1" />
              )}
              Discover jobs
            </Button>
          </div>
        </div>

        {/* Job list */}
        <div ref={listRef} className="flex-1 overflow-y-auto p-4 space-y-3">
          {isLoading &&
            Array.from({ length: 5 }).map((_, i) => (
              <Card key={i} className="p-4">
                <div className="flex gap-3">
                  <Skeleton className="h-10 w-10 rounded-full" />
                  <div className="flex-1 space-y-2">
                    <Skeleton className="h-4 w-48" />
                    <Skeleton className="h-3 w-32" />
                    <Skeleton className="h-3 w-full" />
                  </div>
                </div>
              </Card>
            ))}
          {isError && (
            <div className="text-center py-12 text-muted-foreground space-y-3">
              <p>We couldn&apos;t load jobs.</p>
              <Button variant="outline" onClick={() => refetch()}>
                Try again
              </Button>
            </div>
          )}
          {!isLoading && !isError && allJobs.length === 0 && (
            <div className="text-center py-12 text-muted-foreground">
              <p className="text-lg font-medium">No jobs found</p>
              <p className="text-sm mt-1">
                Try adjusting your filters or discover new jobs.
              </p>
            </div>
          )}
          {allJobs.map((job, idx) => (
            <div key={job.id} data-job-card>
              <JobCardItem
                job={job}
                selected={idx === selectedIdx}
                onSelect={() => setSelectedIdx(idx)}
              />
            </div>
          ))}
          <div ref={sentinelRef} className="h-4" />
          {isFetchingNextPage && (
            <div className="flex justify-center py-4">
              <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
