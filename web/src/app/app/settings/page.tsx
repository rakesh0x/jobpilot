"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/providers";
import type { MatchPrefs, MatchWeights, Settings } from "@/lib/types";
import Link from "next/link";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ChipInput } from "@/components/chip-input";
import { toast } from "sonner";
import { Download, Trash2 } from "lucide-react";

const WEIGHT_KEYS: { key: keyof MatchWeights; label: string }[] = [
  { key: "skills", label: "Skills" },
  { key: "role", label: "Role" },
  { key: "experience", label: "Experience" },
  { key: "location", label: "Location" },
  { key: "education_projects", label: "Education and projects" },
  { key: "employment_salary", label: "Employment type and salary" },
];

export default function SettingsPage() {
  const qc = useQueryClient();
  const router = useRouter();
  const { logout } = useAuth();
  const [deleteOpen, setDeleteOpen] = useState(false);

  const { data: settings, isLoading } = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<Settings>("/settings"),
  });

  // Unsaved edits. Null means the form shows the saved settings.
  const [draft, setDraft] = useState<Settings | null>(null);
  const current = draft ?? settings;

  const save = useMutation({
    mutationFn: ({ match_weights, match_prefs }: Settings) =>
      api.put<Settings>("/settings", { match_weights, match_prefs }),
    onSuccess: (saved) => {
      qc.setQueryData(["settings"], saved);
      setDraft(null);
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
      toast.success("Settings saved. Your matches are updated.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const deleteAccount = useMutation({
    mutationFn: () => api.delete("/me"),
    onSuccess: () => {
      logout();
      router.replace("/");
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

  if (!current) return <p className="p-6 text-muted-foreground">We couldn&apos;t load your settings. Please refresh.</p>;

  const weights = current.match_weights;
  const prefs = current.match_prefs;
  const weightSum = WEIGHT_KEYS.reduce((sum, { key }) => sum + weights[key], 0);
  const setPrefs = (patch: Partial<MatchPrefs>) => setDraft({ ...current, match_prefs: { ...prefs, ...patch } });

  const switches = [
    { key: "include_stale", label: "Include old listings" },
    { key: "include_unknown_location", label: "Include jobs with no location" },
    { key: "hide_agencies", label: "Hide recruitment agencies" },
  ] as const;
  const lists = [
    { key: "excluded_companies", label: "Excluded companies" },
    { key: "excluded_title_keywords", label: "Excluded title keywords" },
    { key: "boost_title_keywords", label: "Boosted title keywords" },
  ] as const;

  return (
    <div className="p-4 md:p-6 space-y-6 max-w-3xl">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Settings</h1>
        <Button onClick={() => save.mutate(current)} disabled={!draft || weightSum !== 100 || save.isPending}>
          {draft ? "Save changes" : "Saved"}
        </Button>
      </div>

      {/* Match weights */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Match weights
            <span className="ml-2 text-sm font-normal text-muted-foreground">
              (total {weightSum})
            </span>
            {weightSum !== 100 && (
              <Badge variant="destructive" className="ml-2 text-xs">
                Must equal 100
              </Badge>
            )}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {WEIGHT_KEYS.map(({ key, label }) => (
            <div key={key} className="space-y-1">
              <div className="flex justify-between text-sm">
                <span>{label}</span>
                <span className="text-muted-foreground">{weights[key]}</span>
              </div>
              <Slider
                aria-label={label}
                value={[weights[key]]}
                onValueChange={(v) => 
                  setDraft({ ...current, match_weights: { ...weights, [key]: Array.isArray(v) ? v[0] : v } })
                }
                min={0}
                max={100}
                step={5}
              />
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Match filters</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">
            Target roles, locations and salary are on{" "}
            <Link href="/app/profile" className="underline">
              your profile
            </Link>
            .
          </p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-1">
              <Label htmlFor="min-score">Minimum score to show</Label>
              <Input
                id="min-score"
                type="number"
                min={0}
                max={100}
                value={prefs.min_score_to_show}
                onChange={(e) => setPrefs({ min_score_to_show: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="gap">Levels above yours to include</Label>
              <Input
                id="gap"
                type="number"
                min={0}
                max={4}
                value={prefs.max_seniority_gap}
                onChange={(e) => setPrefs({ max_seniority_gap: Number(e.target.value) })}
              />
            </div>
          </div>
          <Separator />
          <div className="space-y-2">
            {switches.map(({ key, label }) => (
              <div key={key} className="flex items-center justify-between">
                <Label htmlFor={key}>{label}</Label>
                <Switch id={key} checked={prefs[key]} onCheckedChange={(v) => setPrefs({ [key]: v })} />
              </div>
            ))}
          </div>
          <Separator />
          {lists.map(({ key, label }) => (
            <ChipInput key={key} label={label} values={prefs[key]} onChange={(v) => setPrefs({ [key]: v })} />
          ))}
        </CardContent>
      </Card>

      {/* Account */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Account</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Button
            variant="outline"
            onClick={() => api.download("/me/export", "jobpilot-export.json").catch((e) => toast.error(errorMessage(e)))}
          >
            <Download className="h-4 w-4 mr-1" />
            Export my data
          </Button>
          <div>
            <Button
              variant="destructive"
              onClick={() => setDeleteOpen(true)}
            >
              <Trash2 className="h-4 w-4 mr-1" />
              Delete account
            </Button>
          </div>
        </CardContent>
      </Card>

      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete account</DialogTitle>
            <DialogDescription>
              This will permanently delete your account and all data. This cannot
              be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => deleteAccount.mutate()}
              disabled={deleteAccount.isPending}
            >
              Delete forever
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
