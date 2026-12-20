"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, detailMessage } from "@/lib/api";
import type {
  ApplicationDetail,
  ApplicationEvent,
  Materials,
} from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { toast } from "sonner";
import {
  ExternalLink,
  Download,
  Sparkles,
  Loader2,
  FileText,
  Clock,
} from "lucide-react";

const STATUSES = [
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

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function timeAgo(date: string) {
  const diff = Date.now() - new Date(date).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

function ApplicationContent() {
  const params = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const id = params.get("id");
  const jobId = params.get("job_id");

  const [appId, setAppId] = useState(id);
  const [generating, setGenerating] = useState(false);
  const [streamText, setStreamText] = useState<Record<string, string>>({});
  const [showApplyPrompt, setShowApplyPrompt] = useState(false);
  const [materialsTab, setMaterialsTab] = useState("resume");
  const [editedMaterials, setEditedMaterials] = useState<Record<string, string>>({});

  // Create application from job_id if needed
  useEffect(() => {
    if (jobId && !appId) {
      api
        .post<{ id: string }>("/applications", { job_id: jobId, status: "interested" })
        .then((r) => {
          setAppId(r.id);
          router.replace(`/app/application?id=${r.id}`);
        })
        .catch((e) => toast.error("Failed to create application"));
    }
  }, [jobId, appId, router]);

  const { data: app, isLoading } = useQuery({
    queryKey: ["application", appId],
    queryFn: () => api.get<ApplicationDetail>(`/applications/${appId}`),
    enabled: !!appId,
  });

  const { data: events } = useQuery({
    queryKey: ["application-events", appId],
    queryFn: () => api.get<ApplicationEvent[]>(`/applications/${appId}/events`),
    enabled: !!appId,
  });

  const { data: materials, refetch: refetchMaterials } = useQuery({
    queryKey: ["materials", appId],
    queryFn: () => api.get<Materials>(`/applications/${appId}/materials`),
    enabled: !!appId,
  });

  const updateStatus = useMutation({
    mutationFn: (status: string) =>
      api.patch(`/applications/${appId}`, { status }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["application", appId] });
      qc.invalidateQueries({ queryKey: ["application-events", appId] });
    },
  });

  const updateNotes = useMutation({
    mutationFn: (notes: string) =>
      api.patch(`/applications/${appId}`, { notes }),
  });

  const saveMaterial = useMutation({
    mutationFn: ({ kind, content }: { kind: string; content: string }) =>
      api.put(`/applications/${appId}/materials/${kind}`, { content }),
    onSuccess: () => {
      refetchMaterials();
      toast.success("Material saved");
    },
  });

  const handleGenerate = useCallback(async () => {
    if (!appId) return;
    setGenerating(true);
    setStreamText({});
    try {
      const res = await api.stream(`/applications/${appId}/materials/generate`);
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        toast.error(
          detailMessage(err, `Error ${res.status}`),
        );
        setGenerating(false);
        return;
      }
      const reader = res.body?.getReader();
      if (!reader) return;
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          if (!line.trim()) continue;
          try {
            const evt = JSON.parse(line);
            if (evt.type === "chunk" && evt.section) {
              setStreamText((prev) => ({
                ...prev,
                [evt.section]: (prev[evt.section] ?? "") + evt.text,
              }));
            } else if (evt.type === "error") {
              toast.error(evt.message ?? "Generation error");
            }
          } catch {
            // ignore malformed lines
          }
        }
      }
      refetchMaterials();
    } catch (e) {
      toast.error("Stream failed");
    } finally {
      setGenerating(false);
    }
  }, [appId, refetchMaterials]);

  const handleApplyClick = useCallback(() => {
    if (!app?.job?.apply_url || !appId) return;
    window.open(app.job.apply_url, "_blank");
    api.post(`/applications/${appId}/apply-link-opened`).catch(() => {});
    setShowApplyPrompt(true);
  }, [app, appId]);

  if (isLoading || !appId) {
    return (
      <div className="p-4 md:p-6 space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-48" />
      </div>
    );
  }

  if (!app) return <div className="p-6">Application not found</div>;

  const matContent = (kind: string) =>
    editedMaterials[kind] ??
    streamText[kind] ??
    (materials as Record<string, string | null> | undefined)?.[kind] ??
    "";

  return (
    <div className="p-4 md:p-6 space-y-6 max-w-4xl">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold">{app.job_title}</h1>
        <p className="text-muted-foreground">{app.company_name}</p>
      </div>

      {/* Status + Actions */}
      <div className="flex flex-wrap items-center gap-3">
        <Select value={app.status} onValueChange={(v) => { if (v) updateStatus.mutate(v); }}>
          <SelectTrigger className="w-40">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {STATUSES.map((s) => (
              <SelectItem key={s} value={s}>
                {s}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {app.job?.apply_url && (
          <Button variant="outline" onClick={handleApplyClick}>
            <ExternalLink className="h-4 w-4 mr-1" />
            Apply
          </Button>
        )}
      </div>

      {/* Notes */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Notes</CardTitle>
        </CardHeader>
        <CardContent>
          <Textarea
            defaultValue={app.notes ?? ""}
            placeholder="Add notes..."
            onBlur={(e) => {
              if (e.target.value !== (app.notes ?? "")) {
                updateNotes.mutate(e.target.value);
              }
            }}
          />
        </CardContent>
      </Card>

      {/* Materials */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <FileText className="h-4 w-4" />
            Materials
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <Button
            onClick={handleGenerate}
            disabled={generating}
          >
            {generating ? (
              <Loader2 className="h-4 w-4 mr-1 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4 mr-1" />
            )}
            {generating ? "Generating..." : "Generate Materials"}
          </Button>

          <Tabs value={materialsTab} onValueChange={setMaterialsTab}>
            <TabsList>
              <TabsTrigger value="resume">Resume</TabsTrigger>
              <TabsTrigger value="cover_letter">Cover Letter</TabsTrigger>
              <TabsTrigger value="answers">Answers</TabsTrigger>
            </TabsList>
            {["resume", "cover_letter", "answers"].map((kind) => (
              <TabsContent key={kind} value={kind} className="space-y-3">
                <Textarea
                  value={matContent(kind)}
                  onChange={(e) =>
                    setEditedMaterials((prev) => ({
                      ...prev,
                      [kind]: e.target.value,
                    }))
                  }
                  placeholder={
                    generating ? "Generating..." : "Generate materials first"
                  }
                  className="min-h-[300px] font-mono text-sm"
                />
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    onClick={() =>
                      saveMaterial.mutate({
                        kind,
                        content: matContent(kind),
                      })
                    }
                    disabled={!matContent(kind)}
                  >
                    Save
                  </Button>
                  <a
                    href={`${BASE}/api/applications/${appId}/materials/${kind}.docx`}
                    download
                    className="inline-flex items-center justify-center h-7 gap-1 rounded-[min(var(--radius-md),12px)] px-2.5 text-[0.8rem] font-medium border border-border bg-background hover:bg-muted"
                  >
                    <Download className="h-3 w-3" />
                    DOCX
                  </a>
                  <a
                    href={`${BASE}/api/applications/${appId}/materials/${kind}.pdf`}
                    download
                    className="inline-flex items-center justify-center h-7 gap-1 rounded-[min(var(--radius-md),12px)] px-2.5 text-[0.8rem] font-medium border border-border bg-background hover:bg-muted"
                  >
                    <Download className="h-3 w-3" />
                    PDF
                  </a>
                </div>
              </TabsContent>
            ))}
          </Tabs>
        </CardContent>
      </Card>

      {/* Event history */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <Clock className="h-4 w-4" />
            History
          </CardTitle>
        </CardHeader>
        <CardContent>
          {events && events.length > 0 ? (
            <div className="space-y-3">
              {events.map((evt) => (
                <div
                  key={evt.id}
                  className="flex items-start gap-3 text-sm"
                >
                  <div className="w-2 h-2 mt-1.5 rounded-full bg-primary shrink-0" />
                  <div>
                    <span className="font-medium">{evt.kind.replace(/_/g, " ")}</span>
                    {evt.detail && (
                      <span className="text-muted-foreground ml-1">
                        — {evt.detail}
                      </span>
                    )}
                    <p className="text-xs text-muted-foreground">
                      {timeAgo(evt.created_at)}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">No events yet</p>
          )}
        </CardContent>
      </Card>

      {/* "Did you submit?" dialog */}
      <Dialog open={showApplyPrompt} onOpenChange={setShowApplyPrompt}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Did you submit your application?</DialogTitle>
            <DialogDescription>
              Mark this application as applied if you submitted it on the company&apos;s
              site.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowApplyPrompt(false)}>
              Not yet
            </Button>
            <Button
              onClick={() => {
                updateStatus.mutate("applied");
                setShowApplyPrompt(false);
                toast.success("Marked as applied");
              }}
            >
              Yes, mark as applied
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export default function ApplicationPage() {
  return (
    <Suspense
      fallback={
        <div className="p-6">
          <Skeleton className="h-8 w-64" />
        </div>
      }
    >
      <ApplicationContent />
    </Suspense>
  );
}
