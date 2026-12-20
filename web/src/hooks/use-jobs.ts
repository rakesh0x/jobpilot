"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { JobsResponse, JobDetail, JobCard } from "@/lib/types";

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

export function useJobActions() {
  const qc = useQueryClient();

  const save = useMutation({
    mutationFn: (id: string) => api.post(`/jobs/${id}/save`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const unsave = useMutation({
    mutationFn: (id: string) => api.post(`/jobs/${id}/unsave`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const hide = useMutation({
    mutationFn: ({ id, reasons }: { id: string; reasons: string[] }) =>
      api.post(`/jobs/${id}/hide`, { reasons }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const unhide = useMutation({
    mutationFn: (id: string) => api.post(`/jobs/${id}/unhide`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const feedback = useMutation({
    mutationFn: ({
      id,
      rating,
      reasons,
    }: {
      id: string;
      rating: "up" | "down";
      reasons?: string[];
    }) => api.post(`/jobs/${id}/feedback`, { rating, reasons }),
  });

  return { save, unsave, hide, unhide, feedback };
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
    onSettled: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
}
