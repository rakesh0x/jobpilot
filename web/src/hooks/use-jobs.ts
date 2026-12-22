"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { FeedbackIn, FeedbackResponse, JobsResponse, JobDetail, JobCard } from "@/lib/types";

interface JobFilters {
  q?: string;
  skills?: string;
  location?: string;
  remote?: string;
  type?: string;
  level?: string;
  size?: string;
  source?: string;
  min_score?: number;
  posted_within?: number;
  include_stale?: boolean;
  sort?: string;
  saved?: boolean;
  hidden?: boolean;
}

export function useJobs(filters: JobFilters = {}) {
  return useInfiniteQuery({
    queryKey: ["jobs", filters],
    queryFn: ({ pageParam }) =>
      api.get<JobsResponse>("/jobs", {
        ...filters,
        cursor: pageParam,
        limit: 25,
      } as Record<string, string | number | boolean | undefined>),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}

export function useJob(id: string | null) {
  return useQuery({
    queryKey: ["job", id],
    queryFn: () => api.get<JobDetail>(`/jobs/${id}`),
    enabled: !!id,
  });
}

export function useJobFeedback(id: string) {
  return useMutation({
    mutationFn: (body: FeedbackIn) => api.post<FeedbackResponse>(`/jobs/${id}/feedback`, body),
  });
}

export function useOptimisticToggle(
  field: "saved" | "hidden",
  action: "save" | "unsave" | "hide" | "unhide",
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      action === "hide"
        ? api.post(`/jobs/${id}/${action}`, { reasons: [] })
        : api.post(`/jobs/${id}/${action}`),
    onMutate: async (id) => {
      await qc.cancelQueries({ queryKey: ["jobs"] });
      qc.setQueriesData<{ pages: { items: JobCard[] }[] }>(
        { queryKey: ["jobs"] },
        (old) => {
          if (!old) return old;
          return {
            ...old,
            pages: old.pages.map((p) => ({
              ...p,
              items: p.items.map((j) =>
                j.id === id
                  ? { ...j, [field]: action === "save" || action === "hide" }
                  : j,
              ),
            })),
          };
        },
      );
    },
    onSettled: (_data, _err, id) => {
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["job", id] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
  });
}
