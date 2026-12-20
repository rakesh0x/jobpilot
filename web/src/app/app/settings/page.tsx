"use client";

import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/providers";
import type { Settings } from "@/lib/types";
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { toast } from "sonner";
import { Download, Trash2, X, Plus } from "lucide-react";

const WEIGHT_KEYS = [
  { key: "skills", label: "Skills" },
  { key: "role_relevance", label: "Role Relevance" },
  { key: "experience_seniority", label: "Experience" },
  { key: "location_remote", label: "Location" },
  { key: "education_projects", label: "Education & Projects" },
  { key: "employment_salary", label: "Employment & Salary" },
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

  const [weights, setWeights] = useState<Record<string, number>>({});
  const [prefs, setPrefs] = useState<Record<string, unknown>>({});
  const [newItem, setNewItem] = useState<Record<string, string>>({});

  useEffect(() => {
    if (settings) {
      setWeights(settings.match_weights);
      setPrefs(settings.match_prefs as unknown as Record<string, unknown>);
    }
  }, [settings]);

  const save = useMutation({
    mutationFn: () =>
      api.put("/settings", { match_weights: weights, match_prefs: prefs }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["settings"] });
      toast.success("Settings saved");
    },
    onError: () => toast.error("Failed to save"),
  });

  const deleteAccount = useMutation({
    mutationFn: () => api.delete("/me"),
    onSuccess: () => {
      logout();
      router.replace("/");
    },
  });

  const weightSum = Object.values(weights).reduce((a, b) => a + b, 0);

  if (isLoading) {
    return (
      <div className="p-4 md:p-6 space-y-4">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-64" />
      </div>
    );
  }

  const arrayFields = [
    { key: "target_roles", label: "Target Roles" },
    { key: "preferred_locations", label: "Preferred Locations" },
    { key: "employment_types", label: "Employment Types" },
    { key: "excluded_companies", label: "Excluded Companies" },
    { key: "excluded_title_keywords", label: "Excluded Title Keywords" },
    { key: "boost_title_keywords", label: "Boost Title Keywords" },
  ];

  return (
    <div className="p-4 md:p-6 space-y-6 max-w-3xl">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Settings</h1>
        <Button onClick={() => save.mutate()} disabled={save.isPending}>
          Save
        </Button>
      </div>

      {/* Match Weights */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Match Weights
            <span className="ml-2 text-sm font-normal text-muted-foreground">
              (sum: {weightSum})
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
                <span className="text-muted-foreground">{weights[key] ?? 0}</span>
              </div>
              <Slider
                value={[weights[key] ?? 0]}
                onValueChange={(v) => setWeights((p) => ({ ...p, [key]: Array.isArray(v) ? v[0] : v }))}
                min={0}
                max={100}
                step={5}
              />
            </div>
          ))}
        </CardContent>
      </Card>

      {/* Match Preferences */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Match Preferences</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-1">
              <Label>Min Score to Show</Label>
              <Input
                type="number"
                value={(prefs.min_score_to_show as number) ?? 40}
                onChange={(e) =>
                  setPrefs((p) => ({
                    ...p,
                    min_score_to_show: Number(e.target.value),
                  }))
                }
              />
            </div>
            <div className="space-y-1">
              <Label>Max Seniority Gap</Label>
              <Input
                type="number"
                value={(prefs.max_seniority_gap as number) ?? 1}
                onChange={(e) =>
                  setPrefs((p) => ({
                    ...p,
                    max_seniority_gap: Number(e.target.value),
                  }))
                }
              />
            </div>
            <div className="space-y-1">
              <Label>Experience Level</Label>
              <Select
                value={(prefs.experience_level as string) ?? ""}
                onValueChange={(v: string | null) =>
                  v != null && setPrefs((p) => ({ ...p, experience_level: v }))
                }
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select..." />
                </SelectTrigger>
                <SelectContent>
                  {["intern", "junior", "mid", "senior", "lead", "principal"].map(
                    (l) => (
                      <SelectItem key={l} value={l}>
                        {l}
                      </SelectItem>
                    ),
                  )}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>Remote Preference</Label>
              <Select
                value={(prefs.remote_preference as string) ?? ""}
                onValueChange={(v: string | null) =>
                  v != null && setPrefs((p) => ({ ...p, remote_preference: v }))
                }
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select..." />
                </SelectTrigger>
                <SelectContent>
                  {["any", "remote_only", "hybrid", "on_site"].map((v) => (
                    <SelectItem key={v} value={v}>
                      {v.replace(/_/g, " ")}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>Min Salary</Label>
              <Input
                type="number"
                value={(prefs.min_salary as number) ?? ""}
                onChange={(e) =>
                  setPrefs((p) => ({
                    ...p,
                    min_salary: e.target.value ? Number(e.target.value) : null,
                  }))
                }
                placeholder="Optional"
              />
            </div>
          </div>

          <Separator />

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <Label>Include Stale Jobs</Label>
              <Switch
                checked={(prefs.include_stale as boolean) ?? false}
                onCheckedChange={(v) =>
                  setPrefs((p) => ({ ...p, include_stale: v }))
                }
              />
            </div>
            <div className="flex items-center justify-between">
              <Label>Include Unknown Location</Label>
              <Switch
                checked={(prefs.include_unknown_location as boolean) ?? true}
                onCheckedChange={(v) =>
                  setPrefs((p) => ({ ...p, include_unknown_location: v }))
                }
              />
            </div>
            <div className="flex items-center justify-between">
              <Label>Hide Agencies</Label>
              <Switch
                checked={(prefs.hide_agencies as boolean) ?? true}
                onCheckedChange={(v) =>
                  setPrefs((p) => ({ ...p, hide_agencies: v }))
                }
              />
            </div>
          </div>

          <Separator />

          {/* Array fields */}
          {arrayFields.map(({ key, label }) => (
            <div key={key} className="space-y-2">
              <Label>{label}</Label>
              <div className="flex flex-wrap gap-1">
                {((prefs[key] as string[]) ?? []).map((item, i) => (
                  <Badge key={i} variant="secondary" className="gap-1">
                    {item}
                    <button
                      onClick={() =>
                        setPrefs((p) => ({
                          ...p,
                          [key]: ((p[key] as string[]) ?? []).filter(
                            (_, j) => j !== i,
                          ),
                        }))
                      }
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </Badge>
                ))}
              </div>
              <div className="flex gap-2">
                <Input
                  value={newItem[key] ?? ""}
                  onChange={(e) =>
                    setNewItem((p) => ({ ...p, [key]: e.target.value }))
                  }
                  placeholder={`Add ${label.toLowerCase()}...`}
                  className="max-w-xs"
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && newItem[key]?.trim()) {
                      setPrefs((p) => ({
                        ...p,
                        [key]: [
                          ...((p[key] as string[]) ?? []),
                          newItem[key].trim(),
                        ],
                      }));
                      setNewItem((p) => ({ ...p, [key]: "" }));
                    }
                  }}
                />
                <Button
                  variant="outline"
                  size="icon"
                  onClick={() => {
                    if (newItem[key]?.trim()) {
                      setPrefs((p) => ({
                        ...p,
                        [key]: [
                          ...((p[key] as string[]) ?? []),
                          newItem[key].trim(),
                        ],
                      }));
                      setNewItem((p) => ({ ...p, [key]: "" }));
                    }
                  }}
                >
                  <Plus className="h-4 w-4" />
                </Button>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      {/* Account */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Account</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Button variant="outline" render={<a href={`${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}/api/me/export`} download />}>
            <Download className="h-4 w-4 mr-1" />
            Export My Data
          </Button>
          <div>
            <Button
              variant="destructive"
              onClick={() => setDeleteOpen(true)}
            >
              <Trash2 className="h-4 w-4 mr-1" />
              Delete Account
            </Button>
          </div>
        </CardContent>
      </Card>

      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete Account</DialogTitle>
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
              Delete Forever
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
