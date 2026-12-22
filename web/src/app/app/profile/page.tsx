"use client";

import { useState, useRef } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import type { Profile, Resume } from "@/lib/types";
import { addSkill, confirmItems, itemViews, LIST_SECTIONS, removeItem } from "@/lib/profile-items";
import { JobPreferences } from "@/components/job-preferences";
import { humanize } from "@/lib/format";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { toast } from "sonner";
import {
  Upload,
  X,
  Plus,
  Globe,
  Check,
} from "lucide-react";

function GithubIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" className={className}>
      <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.531 1.032 1.531 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z" />
    </svg>
  );
}

function LinkedinIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" className={className}>
      <path d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 01-2.063-2.065 2.064 2.064 0 112.063 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z" />
    </svg>
  );
}

export default function ProfilePage() {
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);

  const { data: profile, isLoading } = useQuery({
    queryKey: ["profile"],
    queryFn: () => api.get<Profile>("/profile"),
  });

  // Unsaved edits. Null means the form shows the saved profile.
  const [draft, setDraft] = useState<Profile | null>(null);
  const [newSkill, setNewSkill] = useState("");
  const [importUrl, setImportUrl] = useState("");
  const [importType, setImportType] = useState<string | null>(null);
  const [linkedinText, setLinkedinText] = useState("");

  const current = draft ?? profile;

  const saveProfile = useMutation({
    mutationFn: (p: Profile) => api.put<Profile>("/profile", p),
    onSuccess: (saved) => {
      qc.setQueryData(["profile"], saved);
      setDraft(null);
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
      toast.success("Profile saved. Your matches are updated.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const uploadResume = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      const resume = await api.upload<Resume>("/resumes", fd);
      return api.post<Profile>(`/profile/from-resume/${resume.id}`);
    },
    onSuccess: (saved) => {
      qc.setQueryData(["profile"], saved);
      setDraft(null);
      toast.success("Resume uploaded and profile extracted");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const importSource = useMutation({
    mutationFn: async ({ type, data }: { type: string; data: unknown }) => {
      if (type === "linkedin-text") {
        await api.post("/profile/imports/linkedin-text", data);
      } else if (type === "github") {
        await api.post("/profile/imports/github", data);
      } else if (type === "portfolio") {
        await api.post("/profile/imports/portfolio", data);
      }
    },
    onSuccess: (_result, { type }) => {
      qc.invalidateQueries({ queryKey: ["profile"] });
      toast.success(
        type === "linkedin-text"
          ? "Imported. Confirm the new items below."
          : "Import queued. New items appear here after the next sync.",
      );
      setImportType(null);
      setImportUrl("");
      setLinkedinText("");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  if (isLoading) {
    return (
      <div className="p-4 md:p-6 space-y-4">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-64" />
      </div>
    );
  }

  if (!current) return <p className="p-6 text-muted-foreground">We couldn&apos;t load your profile. Please refresh.</p>;

  const textFields = [
    { key: "full_name", label: "Full name" },
    { key: "email", label: "Email" },
    { key: "phone", label: "Phone" },
    { key: "location", label: "Location" },
    { key: "linkedin_url", label: "LinkedIn URL" },
    { key: "github_url", label: "GitHub URL" },
    { key: "portfolio_url", label: "Portfolio URL" },
  ] as const;

  const skills = itemViews(current, "skills");
  const hasUnconfirmed = [skills, ...LIST_SECTIONS.map(({ key }) => itemViews(current, key))]
    .flat()
    .some((i) => !i.confirmed);
  const commitSkill = () => {
    setDraft(addSkill(current, newSkill));
    setNewSkill("");
  };

  return (
    <div className="p-4 md:p-6 space-y-6 max-w-3xl">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Profile</h1>
        <Button onClick={() => saveProfile.mutate(current)} disabled={!draft || saveProfile.isPending}>
          {draft ? "Save changes" : "Saved"}
        </Button>
      </div>

      {hasUnconfirmed && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3 text-sm">
          <span>Imported items count towards matching only after you confirm them.</span>
          <Button variant="outline" size="sm" onClick={() => setDraft(confirmItems(current))}>
            Confirm all
          </Button>
        </div>
      )}

      {/* Import actions */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Import</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) uploadResume.mutate(f);
            }}
          />
          <Button
            variant="outline"
            size="sm"
            onClick={() => fileRef.current?.click()}
            disabled={uploadResume.isPending}
          >
            <Upload className="h-4 w-4 mr-1" />
            Upload Resume
          </Button>
          <Dialog
            open={importType === "linkedin-text"}
            onOpenChange={(o) => setImportType(o ? "linkedin-text" : null)}
          >
            <DialogTrigger render={<Button variant="outline" size="sm" />}>
              <LinkedinIcon className="h-4 w-4 mr-1" />
              LinkedIn Text
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Paste LinkedIn Profile Text</DialogTitle>
              </DialogHeader>
              <Textarea
                value={linkedinText}
                onChange={(e) => setLinkedinText(e.target.value)}
                placeholder="Paste your LinkedIn profile text here..."
                className="min-h-[200px]"
              />
              <Button
                onClick={() =>
                  importSource.mutate({
                    type: "linkedin-text",
                    data: { text: linkedinText },
                  })
                }
                disabled={!linkedinText || importSource.isPending}
              >
                Import
              </Button>
            </DialogContent>
          </Dialog>
          <Dialog
            open={importType === "github"}
            onOpenChange={(o) => setImportType(o ? "github" : null)}
          >
            <DialogTrigger render={<Button variant="outline" size="sm" />}>
              <GithubIcon className="h-4 w-4 mr-1" />
              GitHub
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Import from GitHub</DialogTitle>
              </DialogHeader>
              <Input
                value={importUrl}
                onChange={(e) => setImportUrl(e.target.value)}
                placeholder="https://github.com/username"
              />
              <Button
                onClick={() =>
                  importSource.mutate({
                    type: "github",
                    data: { url: importUrl },
                  })
                }
                disabled={!importUrl || importSource.isPending}
              >
                Import
              </Button>
            </DialogContent>
          </Dialog>
          <Dialog
            open={importType === "portfolio"}
            onOpenChange={(o) => setImportType(o ? "portfolio" : null)}
          >
            <DialogTrigger render={<Button variant="outline" size="sm" />}>
              <Globe className="h-4 w-4 mr-1" />
              Portfolio
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Import from Portfolio</DialogTitle>
              </DialogHeader>
              <Input
                value={importUrl}
                onChange={(e) => setImportUrl(e.target.value)}
                placeholder="https://your-portfolio.com"
              />
              <Button
                onClick={() =>
                  importSource.mutate({
                    type: "portfolio",
                    data: { url: importUrl },
                  })
                }
                disabled={!importUrl || importSource.isPending}
              >
                Import
              </Button>
            </DialogContent>
          </Dialog>
        </CardContent>
      </Card>

      {/* Basic fields */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Basic Info</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {textFields.map(({ key, label }) => (
            <div key={key} className="space-y-1">
              <Label htmlFor={key}>{label}</Label>
              <Input
                id={key}
                value={current[key] ?? ""}
                onChange={(e) => setDraft({ ...current, [key]: e.target.value || null })}
              />
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">What you&apos;re looking for</CardTitle>
        </CardHeader>
        <CardContent>
          <JobPreferences profile={current} onChange={setDraft} />
        </CardContent>
      </Card>

      {/* Skills */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Skills</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-2">
            {skills.map((s) => (
              <Badge key={s.id} variant={s.confirmed ? "default" : "outline"} className="gap-1">
                {s.label}
                {!s.confirmed && (
                  <button aria-label={`Confirm ${s.label}`} onClick={() => setDraft(confirmItems(current, s.id))}>
                    <Check className="h-3 w-3" />
                  </button>
                )}
                <button aria-label={`Remove ${s.label}`} onClick={() => setDraft(removeItem(current, "skills", s.id))}>
                  <X className="h-3 w-3" />
                </button>
              </Badge>
            ))}
          </div>
          <div className="flex gap-2">
            <Input
              value={newSkill}
              onChange={(e) => setNewSkill(e.target.value)}
              placeholder="Add a skill"
              aria-label="Add a skill"
              className="max-w-xs"
              onKeyDown={(e) => e.key === "Enter" && commitSkill()}
            />
            <Button variant="outline" size="icon" aria-label="Add skill" onClick={commitSkill}>
              <Plus className="h-4 w-4" />
            </Button>
          </div>
        </CardContent>
      </Card>

      {LIST_SECTIONS.map(({ key, label }) => {
        const items = itemViews(current, key);
        if (!items.length) return null;
        return (
          <Card key={key}>
            <CardHeader>
              <CardTitle className="text-base">{label}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {items.map((item) => (
                <div key={item.id} className="flex items-start justify-between gap-2 rounded border p-2">
                  <div className="min-w-0">
                    <p className="text-sm font-medium">{item.label}</p>
                    {item.detail && <p className="text-xs text-muted-foreground">{item.detail}</p>}
                    <Badge variant="outline" className="mt-1 text-[10px]">
                      {humanize(item.source)}
                    </Badge>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    {!item.confirmed && (
                      <Button variant="outline" size="sm" onClick={() => setDraft(confirmItems(current, item.id))}>
                        <Check className="h-3 w-3" />
                        Confirm
                      </Button>
                    )}
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Remove ${item.label}`}
                      onClick={() => setDraft(removeItem(current, key, item.id))}
                    >
                      <X className="h-3 w-3" />
                    </Button>
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
