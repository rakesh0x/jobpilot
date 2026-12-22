"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { BookmarkCheck, EyeOff, Loader2, RefreshCw, Search, SlidersHorizontal } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { SimpleSelect } from "@/components/simple-select";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Separator } from "@/components/ui/separator";
import { JobDetail } from "@/components/job-detail";
import { JobRow } from "@/components/job-row";
import { useJobs } from "@/hooks/use-jobs";
import { api, errorMessage } from "@/lib/api";
import {
  EMPLOYMENT_OPTIONS,
  LEVEL_OPTIONS,
  REMOTE_OPTIONS,
  type DiscoveryRequest,
  type DiscoveryStart,
} from "@/lib/types";
import { humanize, SOURCE_NAMES } from "@/lib/format";
import { toast } from "sonner";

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
const SOURCE_OPTIONS = [ANY, ...Object.entries(SOURCE_NAMES).map(([value, label]) => ({ value, label }))];

function FilterPanel({ filters, onChange }: { filters: Filters; onChange: (f: Filters) => void }) {
  const set = <K extends keyof Filters>(key: K, val: Filters[K]) => onChange({ ...filters, [key]: val });

  return (
    <div className="space-y-5 px-4 pb-6">
      <div>
        <Label className="text-sm font-medium">Skills</Label>
        <Input
          placeholder="e.g. Python, React"
          value={filters.skills}
          onChange={(e) => set("skills", e.target.value)}
          className="mt-1"
        />
      </div>
      <div>
        <Label className="text-sm font-medium">Location</Label>
        <Input
          placeholder="e.g. San Francisco"
          value={filters.location}
          onChange={(e) => set("location", e.target.value)}
          className="mt-1"
        />
      </div>
      <div>
        <Label className="text-sm font-medium">Remote</Label>
        <SimpleSelect
          label="Remote"
          className="mt-1 w-full"
          value={filters.remote || "any"}
          onChange={(v: string) => set("remote", v)}
          options={[ANY, ...REMOTE_OPTIONS.filter((o) => o.value !== "any")]}
        />
      </div>
      <div>
        <Label className="text-sm font-medium">Employment type</Label>
        <SimpleSelect
          label="Type"
          className="mt-1 w-full"
          value={filters.type || "any"}
          onChange={(v: string) => set("type", v)}
          options={[ANY, ...EMPLOYMENT_OPTIONS]}
        />
      </div>
      <div>
        <Label className="text-sm font-medium">Level</Label>
        <SimpleSelect
          label="Level"
          className="mt-1 w-full"
          value={filters.level || "any"}
          onChange={(v: string) => set("level", v)}
          options={[ANY, ...LEVEL_OPTIONS]}
        />
      </div>
      <div>
        <Label className="text-sm font-medium">Source</Label>
        <SimpleSelect
          label="Source"
          className="mt-1 w-full"
          value={filters.source || "any"}
          onChange={(v: string) => set("source", v)}
          options={SOURCE_OPTIONS}
        />
      </div>
      <div>
        <Label className="text-sm font-medium">Min score: {filters.min_score || "your default"}</Label>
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
        <Label className="text-sm font-medium">Posted within</Label>
        <SimpleSelect
          label="Posted within"
          className="mt-1 w-full"
          value={filters.posted_within || "any"}
          onChange={(v: string) => set("posted_within", v)}
          options={POSTED_OPTIONS}
        />
      </div>
      <div>
        <Label className="text-sm font-medium">Sort</Label>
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
        <Label className="text-sm font-medium">Include old listings</Label>
        <Switch checked={filters.include_stale} onCheckedChange={(v) => set("include_stale", v)} />
      </div>
      <Separator />
      <div className="space-y-2">
        <Label className="text-sm font-medium">Quick filters</Label>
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
    if (filters.posted_within && filters.posted_within !== "any") f.posted_within = Number(filters.posted_within);
    if (filters.include_stale) f.include_stale = true;
    if (filters.sort !== "best_fit") f.sort = filters.sort;
    if (filters.saved) f.saved = true;
    if (filters.hidden) f.hidden = true;
    return f;
  }, [filters]);

  const { data, isLoading, isError, refetch, fetchNextPage, hasNextPage, isFetchingNextPage } = useJobs(apiFilters);

  const allJobs = useMemo(() => data?.pages.flatMap((p) => p.items) ?? [], [data]);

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
        api
          .post(`/jobs/${job.id}/${job.saved ? "unsave" : "save"}`)
          .then(() => qc.invalidateQueries({ queryKey: ["jobs"] }));
      } else if (e.key === "h" && allJobs[selectedIdx]) {
        e.preventDefault();
        const job = allJobs[selectedIdx];
        if (job.hidden) {
          api.post(`/jobs/${job.id}/unhide`).then(() => qc.invalidateQueries({ queryKey: ["jobs"] }));
        } else {
          api.post(`/jobs/${job.id}/hide`, { reasons: [] }).then(() => qc.invalidateQueries({ queryKey: ["jobs"] }));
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
    queryFn: () => api.get<DiscoveryRequest | null>("/discovery/latest").catch(() => null),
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

  const selected = allJobs[selectedIdx];
  const activeFilters = Object.keys(apiFilters).filter((k) => k !== "q" && k !== "sort").length;

  /** With the preview pane visible a click selects; on small screens it opens the job. */
  const openInPane = (idx: number) => {
    if (!window.matchMedia("(min-width: 1024px)").matches) return false;
    setSelectedIdx(idx);
    return true;
  };

  return (
    <div className="flex h-[calc(100dvh-7.5rem)] flex-col md:h-dvh">
      <header className="flex shrink-0 flex-wrap items-center gap-2 border-b px-4 py-3">
        <h1 className="mr-2 hidden text-xl font-bold sm:block">Discover</h1>
        <div className="relative min-w-40 flex-1 lg:max-w-md">
          <Search className="absolute top-2.5 left-3 size-4 text-muted-foreground" aria-hidden />
          <Input
            type="search"
            aria-label="Search jobs"
            placeholder="Title, company or keyword"
            className="pl-9"
            value={filters.q}
            onChange={(e) => handleFiltersChange({ ...filters, q: e.target.value })}
          />
        </div>
        <Sheet>
          <SheetTrigger render={<Button variant="outline" />}>
            <SlidersHorizontal />
            Filters
            {activeFilters > 0 && (
              <span className="rounded-sm bg-signal px-1.5 font-mono text-xs text-signal-foreground">
                {activeFilters}
              </span>
            )}
          </SheetTrigger>
          <SheetContent side="right" className="w-80 overflow-y-auto">
            <SheetHeader>
              <SheetTitle className="text-lg font-semibold">Filters</SheetTitle>
            </SheetHeader>
            <FilterPanel filters={filters} onChange={handleFiltersChange} />
            <div className="px-4 pb-6">
              <Button variant="outline" className="w-full" onClick={() => handleFiltersChange(defaultFilters)}>
                Clear filters
              </Button>
            </div>
          </SheetContent>
        </Sheet>
        <div className="ml-auto flex items-center gap-3">
          {discovery && (
            <span className="hidden text-sm text-muted-foreground xl:inline">
              Last search: {humanize(discovery.status)}
            </span>
          )}
          <Button
            aria-label="Find new jobs"
            onClick={() => startDiscovery.mutate()}
            disabled={startDiscovery.isPending}
          >
            {startDiscovery.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            <span className="hidden sm:inline">Find new jobs</span>
          </Button>
        </div>
      </header>

      <div className="grid min-h-0 flex-1 lg:grid-cols-[minmax(20rem,2fr)_3fr]">
        <div ref={listRef} className="overflow-y-auto p-2 lg:border-r">
          {isLoading &&
            Array.from({ length: 7 }).map((_, i) => (
              <div key={i} className="flex gap-3.5 px-3 py-3.5">
                <Skeleton className="size-11 rounded-full" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-4 w-3/4" />
                  <Skeleton className="h-3 w-1/2" />
                  <Skeleton className="h-3 w-2/3" />
                </div>
              </div>
            ))}
          {isError && (
            <div className="space-y-3 py-16 text-center text-muted-foreground">
              <p>We couldn&apos;t load jobs.</p>
              <Button variant="outline" onClick={() => refetch()}>
                Try again
              </Button>
            </div>
          )}
          {!isLoading && !isError && allJobs.length === 0 && (
            <div className="space-y-3 px-6 py-16 text-center">
              <p className="font-semibold">No jobs match these filters</p>
              <p className="text-sm text-muted-foreground">Clear them, or lower your minimum score in Settings.</p>
              <Button variant="outline" onClick={() => handleFiltersChange(defaultFilters)}>
                Clear filters
              </Button>
            </div>
          )}
          {allJobs.map((job, idx) => (
            <JobRow key={job.id} job={job} selected={idx === selectedIdx} onOpen={() => openInPane(idx)} />
          ))}
          <div ref={sentinelRef} className="h-4" />
          {isFetchingNextPage && <Loader2 className="mx-auto my-4 size-5 animate-spin text-muted-foreground" />}
        </div>

        <section aria-label="Job preview" className="hidden overflow-y-auto lg:block">
          {selected && (
            <div key={selected.id} className="mx-auto max-w-4xl p-6 xl:p-8">
              <JobDetail id={selected.id} preview />
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
