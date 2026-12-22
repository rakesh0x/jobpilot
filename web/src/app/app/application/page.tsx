"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, detailMessage, errorMessage } from "@/lib/api";
import {
  APPLICATION_STATUSES,
  type Application,
  type ApplicationEvent,
  type ApplicationUpdate,
  type Material,
  type MaterialSave,
} from "@/lib/types";
import { humanize, timeAgo } from "@/lib/format";
import { SimpleSelect } from "@/components/simple-select";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import Link from "next/link";
import { toast } from "sonner";
import { ExternalLink, Download, Sparkles, Loader2, ArrowLeft } from "lucide-react";

function ApplicationContent() {
  const params = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const id = params.get("id");
  const jobId = params.get("job_id");

  const appId = id;
  const [generating, setGenerating] = useState(false);
  const [streamText, setStreamText] = useState("");
  const [flagged, setFlagged] = useState<{ term: string; message: string }[]>([]);
  const [showApplyPrompt, setShowApplyPrompt] = useState(false);
  const [materialsTab, setMaterialsTab] = useState("resume");
  const [editedMaterials, setEditedMaterials] = useState<Record<string, string>>({});

  // Create application from job_id if needed
  useEffect(() => {
    if (jobId && !appId) {
      api
        .post<{ id: string }>("/applications", { job_id: jobId, status: "interested" })
        .then((r) => {
          router.replace(`/app/application?id=${r.id}`);
        })
        .catch((e) => toast.error(errorMessage(e)));
    }
  }, [jobId, appId, router]);

  const { data: app, isLoading } = useQuery({
    queryKey: ["application", appId],
    queryFn: () => api.get<Application>(`/applications/${appId}`),
    enabled: !!appId,
  });

  const { data: events } = useQuery({
    queryKey: ["application-events", appId],
    queryFn: () => api.get<ApplicationEvent[]>(`/applications/${appId}/events`),
    enabled: !!appId,
  });

  const { data: materials, refetch: refetchMaterials } = useQuery({
    queryKey: ["materials", appId],
    queryFn: () => api.get<Material[]>(`/applications/${appId}/materials`),
    enabled: !!appId,
  });

  const update = useMutation({
    mutationFn: (body: ApplicationUpdate) => api.patch<Application>(`/applications/${appId}`, body),
    onSuccess: (saved) => {
      qc.setQueryData(["application", appId], saved);
      qc.invalidateQueries({ queryKey: ["application-events", appId] });
      qc.invalidateQueries({ queryKey: ["applications"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const saveMaterial = useMutation({
    mutationFn: ({ kind, content }: { kind: string; content: string }) =>
      api.put(`/applications/${appId}/materials/${kind}`, { content_md: content } satisfies MaterialSave),
    onError: (e) => toast.error(errorMessage(e)),
    onSuccess: async (_saved, { kind }) => {
      await refetchMaterials();
      setEditedMaterials((prev) => Object.fromEntries(Object.entries(prev).filter(([k]) => k !== kind)));
      toast.success("Material saved");
    },
  });

  const handleGenerate = useCallback(async () => {
    if (!appId) return;
    setGenerating(true);
    setStreamText("");
    setFlagged([]);
    try {
      const res = await api.stream(`/applications/${appId}/materials/generate`);
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        toast.error(detailMessage(err, `Error ${res.status}`));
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
            if (evt.type === "chunk") {
              setStreamText((prev) => prev + evt.text);
            } else if (evt.type === "done") {
              setEditedMaterials({});
              setFlagged(evt.flagged ?? []);
              toast.success("Materials ready");
            } else if (evt.type === "error") {
              toast.error(evt.message ?? "Generation error");
            }
          } catch {
            // ignore malformed lines
          }
        }
      }
      await refetchMaterials();
      qc.invalidateQueries({ queryKey: ["application", appId] });
      qc.invalidateQueries({ queryKey: ["application-events", appId] });
    } catch {
      toast.error("The connection dropped while generating. Please try again.");
    } finally {
      setStreamText("");
      setGenerating(false);
    }
  }, [appId, qc, refetchMaterials]);

  const handleApplyClick = useCallback(() => {
    if (!app?.job?.apply_url || !appId) return;
    window.open(app.job.apply_url, "_blank", "noopener");
    api.post(`/applications/${appId}/apply-link-opened`).catch(() => {});
    setShowApplyPrompt(true);
  }, [app, appId]);

  const download = (file: string) =>
    api.download(`/applications/${appId}/materials/${file}`, file).catch((e) => toast.error(errorMessage(e)));

  if (isLoading || (!appId && jobId)) {
    return (
      <div className="mx-auto max-w-6xl space-y-4 px-4 py-8 md:px-8">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-48" />
      </div>
    );
  }

  if (!app) return <div className="p-6">Application not found</div>;

  const savedContent = (kind: string) => materials?.find((m) => m.kind === kind)?.content_md ?? "";
  const matContent = (kind: string) => editedMaterials[kind] ?? savedContent(kind);

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 md:px-8">
      <Link
        href="/app/applications"
        className="mb-5 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" />
        All applications
      </Link>
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-3xl font-bold">
            {app.job ? (
              <Link href={`/app/job?id=${app.job_id}`} className="hover:underline">
                {app.job.title}
              </Link>
            ) : (
              "Job no longer available"
            )}
          </h1>
          <p className="mt-1 text-muted-foreground">
            {[app.job?.company?.name, app.job?.location].filter(Boolean).join(", ")}
          </p>
        </div>
        {app.job?.apply_url && (
          <Button variant="signal" size="lg" onClick={handleApplyClick}>
            Apply on company site
            <ExternalLink />
          </Button>
        )}
      </header>

      <div className="mt-8 grid gap-10 lg:grid-cols-[1fr_18rem]">
        <section className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-semibold">Documents</h2>
            <Button variant="outline" onClick={handleGenerate} disabled={generating}>
              {generating ? <Loader2 className="h-4 w-4 mr-1 animate-spin" /> : <Sparkles className="h-4 w-4 mr-1" />}
              {generating ? "Generating…" : "Generate with AI"}
            </Button>
          </div>

          {generating && streamText && (
            <pre className="max-h-60 overflow-y-auto whitespace-pre-wrap rounded-md bg-muted p-3 text-xs">
              {streamText}
            </pre>
          )}
          {flagged.length > 0 && (
            <div className="rounded-md border border-orange-500/50 p-3 text-sm">
              <p className="font-medium">Check these before sending: they aren&apos;t on your confirmed profile.</p>
              <ul className="mt-1 list-disc pl-5">
                {flagged.map((f) => (
                  <li key={f.term}>
                    {f.term}: {f.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <Tabs value={materialsTab} onValueChange={setMaterialsTab}>
            <TabsList>
              <TabsTrigger value="resume">Resume</TabsTrigger>
              <TabsTrigger value="cover_letter">Cover letter</TabsTrigger>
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
                  placeholder="Generate a draft, or write your own here."
                  className="min-h-[26rem] p-4 text-[0.9375rem] leading-relaxed"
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
                    disabled={!matContent(kind).trim() || editedMaterials[kind] === undefined || saveMaterial.isPending}
                  >
                    Save
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={!savedContent(kind) || editedMaterials[kind] !== undefined}
                    title="Save first to download the latest version"
                    onClick={() => download(`${kind}.docx`)}
                  >
                    <Download className="h-3 w-3" />
                    DOCX
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={!savedContent(kind) || editedMaterials[kind] !== undefined}
                    title="Save first to download the latest version"
                    onClick={() => download(`${kind}.pdf`)}
                  >
                    <Download className="h-3 w-3" />
                    PDF
                  </Button>
                </div>
              </TabsContent>
            ))}
          </Tabs>
        </section>

        <aside className="space-y-6">
          <div className="space-y-2">
            <Label>Status</Label>
            <SimpleSelect
              label="Status"
              className="w-full"
              value={app.status}
              onChange={(status) => update.mutate({ status: status as ApplicationUpdate["status"] })}
              options={APPLICATION_STATUSES.map((s) => ({ value: s as string, label: humanize(s) }))}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="follow-up">Follow up on</Label>
            <Input
              id="follow-up"
              type="date"
              className="w-full"
              value={app.next_follow_up_at?.slice(0, 10) ?? ""}
              onChange={(e) =>
                update.mutate({ next_follow_up_at: e.target.value ? `${e.target.value}T12:00:00Z` : null })
              }
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="notes">Notes</Label>
            <Textarea
              id="notes"
              className="min-h-28"
              defaultValue={app.notes ?? ""}
              placeholder="Add notes..."
              onBlur={(e) => {
                if (e.target.value !== (app.notes ?? "")) {
                  update.mutate({ notes: e.target.value });
                }
              }}
            />
          </div>
          <section>
            <h2 className="mb-3 text-lg font-semibold">History</h2>
            {events && events.length > 0 ? (
              <div className="space-y-3">
                {events.map((evt) => (
                  <div key={evt.id} className="flex items-start gap-3 text-sm">
                    <div className="w-2 h-2 mt-1.5 rounded-full bg-signal shrink-0" />
                    <div>
                      <span className="font-medium">{humanize(evt.kind)}</span>
                      {(evt.to_status || evt.note) && (
                        <span className="text-muted-foreground ml-2">
                          {[
                            evt.to_status &&
                              `${evt.from_status ? `${humanize(evt.from_status)} → ` : ""}${humanize(evt.to_status)}`,
                            evt.note,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                      )}
                      <p className="text-xs text-muted-foreground">{timeAgo(evt.created_at)}</p>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">No events yet</p>
            )}
          </section>
        </aside>
      </div>

      {/* "Did you submit?" dialog */}
      <Dialog open={showApplyPrompt} onOpenChange={setShowApplyPrompt}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Did you submit your application?</DialogTitle>
            <DialogDescription>
              Mark this application as applied if you submitted it on the company&apos;s site.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowApplyPrompt(false)}>
              Not yet
            </Button>
            <Button
              onClick={() => {
                update.mutate({ status: "applied" });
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
