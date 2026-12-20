"use client";

import { useState, useCallback, useRef, KeyboardEvent } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/providers";
import type { Profile, ProfileItem, Resume } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Upload, X, Loader2, ChevronRight, ChevronLeft, Rocket } from "lucide-react";

const STEPS = ["Upload & Links", "Review Profile", "Preferences"] as const;

const REMOTE_OPTIONS = [
  { value: "any", label: "Any" },
  { value: "remote_only", label: "Remote only" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-site" },
];

const EMP_TYPES = [
  { value: "full_time", label: "Full-time" },
  { value: "part_time", label: "Part-time" },
  { value: "contract", label: "Contract" },
  { value: "internship", label: "Internship" },
];

const LEVELS = ["intern", "junior", "mid", "senior", "lead", "executive"];

export default function OnboardingPage() {
  const router = useRouter();
  const { user } = useAuth();
  const [step, setStep] = useState(0);

  // Step 1 state
  const [resume, setResume] = useState<Resume | null>(null);
  const [uploading, setUploading] = useState(false);
  const [parsing, setParsing] = useState(false);
  const [linkedinUrl, setLinkedinUrl] = useState("");
  const [githubUrl, setGithubUrl] = useState("");
  const [portfolioUrl, setPortfolioUrl] = useState("");
  const [linkedinText, setLinkedinText] = useState("");
  const [importingLinkedin, setImportingLinkedin] = useState(false);

  // Step 2 state
  const [profile, setProfile] = useState<Profile | null>(null);
  const [loadingProfile, setLoadingProfile] = useState(false);
  const [newSkill, setNewSkill] = useState("");
  const [saving, setSaving] = useState(false);

  // Step 3 state
  const [roles, setRoles] = useState<string[]>([]);
  const [roleInput, setRoleInput] = useState("");
  const [locations, setLocations] = useState<string[]>([]);
  const [locationInput, setLocationInput] = useState("");
  const [remote, setRemote] = useState("any");
  const [empTypes, setEmpTypes] = useState<string[]>(["full_time"]);
  const [level, setLevel] = useState("mid");
  const [salary, setSalary] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const fileRef = useRef<HTMLInputElement>(null);

  const handleUpload = useCallback(async (file: File) => {
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await api.upload<Resume>("/resumes", fd);
      setResume(res);
      setParsing(true);
      await api.post(`/profile/from-resume/${res.id}`);
      setParsing(false);
    } catch {
      setParsing(false);
    } finally {
      setUploading(false);
    }
  }, []);

  const handleImportLinkedin = useCallback(async () => {
    if (!linkedinText.trim()) return;
    setImportingLinkedin(true);
    try {
      await api.post("/profile/imports/linkedin-text", { text: linkedinText });
    } finally {
      setImportingLinkedin(false);
    }
  }, [linkedinText]);

  const goToStep2 = useCallback(async () => {
    // Save URLs to profile if any were entered
    if (linkedinUrl || githubUrl || portfolioUrl) {
      const updates: Record<string, string> = {};
      if (linkedinUrl) updates.linkedin_url = linkedinUrl;
      if (githubUrl) updates.github_url = githubUrl;
      if (portfolioUrl) updates.portfolio_url = portfolioUrl;
      await api.put("/profile", updates).catch(() => {});
      if (githubUrl) {
        await api.post("/profile/imports/github", { url: githubUrl }).catch(() => {});
      }
      if (portfolioUrl) {
        await api.post("/profile/imports/portfolio", { url: portfolioUrl }).catch(() => {});
      }
    }
    setLoadingProfile(true);
    try {
      const p = await api.get<Profile>("/profile");
      setProfile(p);
      // Pre-fill roles from profile skills for step 3
      if (p.skills?.length) {
        setRoles((prev) =>
          prev.length ? prev : p.skills.slice(0, 3).map((s) => s.label),
        );
      }
    } finally {
      setLoadingProfile(false);
    }
    setStep(1);
  }, [linkedinUrl, githubUrl, portfolioUrl]);

  const confirmItem = useCallback(
    async (itemId: string) => {
      await api.post(`/profile/items/${itemId}/confirm`);
      setProfile((prev) => {
        if (!prev) return prev;
        const patch = (items: ProfileItem[]) =>
          items.map((i) => (i.id === itemId ? { ...i, confirmed: true } : i));
        return {
          ...prev,
          skills: patch(prev.skills),
          experience: patch(prev.experience),
          education: patch(prev.education),
          projects: patch(prev.projects),
          certifications: patch(prev.certifications),
        };
      });
    },
    [],
  );

  const confirmAll = useCallback(async () => {
    if (!profile) return;
    const allItems = [
      ...profile.skills,
      ...profile.experience,
      ...profile.education,
      ...profile.projects,
      ...profile.certifications,
    ].filter((i) => !i.confirmed);
    await Promise.all(allItems.map((i) => api.post(`/profile/items/${i.id}/confirm`)));
    setProfile((prev) => {
      if (!prev) return prev;
      const patch = (items: ProfileItem[]) =>
        items.map((i) => ({ ...i, confirmed: true }));
      return {
        ...prev,
        skills: patch(prev.skills),
        experience: patch(prev.experience),
        education: patch(prev.education),
        projects: patch(prev.projects),
        certifications: patch(prev.certifications),
      };
    });
  }, [profile]);

  const removeSkill = useCallback((label: string) => {
    setProfile((prev) => {
      if (!prev) return prev;
      return { ...prev, skills: prev.skills.filter((s) => s.label !== label) };
    });
  }, []);

  const addSkill = useCallback(() => {
    const val = newSkill.trim();
    if (!val || !profile) return;
    if (profile.skills.some((s) => s.label.toLowerCase() === val.toLowerCase()))
      return;
    setProfile((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        skills: [
          ...prev.skills,
          {
            id: `new-${Date.now()}`,
            kind: "skill",
            label: val,
            detail: null,
            source: "manual",
            confirmed: true,
          },
        ],
      };
    });
    setNewSkill("");
  }, [newSkill, profile]);

  const saveProfile = useCallback(async () => {
    if (!profile) return;
    setSaving(true);
    try {
      await api.put("/profile", {
        full_name: profile.full_name,
        headline: profile.headline,
        summary: profile.summary,
        linkedin_url: profile.linkedin_url,
        github_url: profile.github_url,
        portfolio_url: profile.portfolio_url,
        skills: profile.skills.map((s) => ({
          label: s.label,
          detail: s.detail,
        })),
      });
    } finally {
      setSaving(false);
    }
    setStep(2);
  }, [profile]);

  const addChip = (
    value: string,
    setter: React.Dispatch<React.SetStateAction<string[]>>,
    inputSetter: React.Dispatch<React.SetStateAction<string>>,
  ) => {
    const val = value.trim();
    if (!val) return;
    setter((prev) => (prev.includes(val) ? prev : [...prev, val]));
    inputSetter("");
  };

  const handleChipKeyDown = (
    e: KeyboardEvent<HTMLInputElement>,
    value: string,
    setter: React.Dispatch<React.SetStateAction<string[]>>,
    inputSetter: React.Dispatch<React.SetStateAction<string>>,
  ) => {
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      addChip(value, setter, inputSetter);
    }
  };

  const handleFinish = useCallback(async () => {
    setSubmitting(true);
    try {
      await api.put("/settings", {
        match_prefs: {
          target_roles: roles,
          preferred_locations: locations,
          remote_preference: remote,
          employment_types: empTypes,
          experience_level: level,
          min_salary: salary ? Number(salary) : null,
        },
      });
      await api.post("/discovery/start");
      router.push("/app/jobs");
    } catch {
      setSubmitting(false);
    }
  }, [roles, locations, remote, empTypes, level, salary, router]);

  if (!user) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background">
      <div className="max-w-2xl mx-auto px-4 py-8">
        {/* Progress */}
        <div className="flex items-center gap-2 mb-8">
          {STEPS.map((label, i) => (
            <div key={label} className="flex items-center gap-2 flex-1">
              <div
                className={`flex items-center justify-center w-8 h-8 rounded-full text-sm font-medium shrink-0 ${
                  i <= step
                    ? "bg-primary text-primary-foreground"
                    : "bg-muted text-muted-foreground"
                }`}
              >
                {i + 1}
              </div>
              <span
                className={`text-sm truncate hidden sm:inline ${
                  i <= step ? "text-foreground" : "text-muted-foreground"
                }`}
              >
                {label}
              </span>
              {i < STEPS.length - 1 && (
                <div
                  className={`flex-1 h-0.5 ${
                    i < step ? "bg-primary" : "bg-muted"
                  }`}
                />
              )}
            </div>
          ))}
        </div>

        {/* Step 1 */}
        {step === 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Upload your resume</CardTitle>
            </CardHeader>
            <CardContent className="space-y-6">
              {/* File upload */}
              <div
                className="border-2 border-dashed rounded-lg p-8 text-center cursor-pointer hover:border-primary transition-colors"
                onClick={() => fileRef.current?.click()}
              >
                <input
                  ref={fileRef}
                  type="file"
                  className="hidden"
                  accept=".pdf,.docx"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUpload(f);
                  }}
                />
                {uploading || parsing ? (
                  <div className="flex flex-col items-center gap-2">
                    <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
                    <p className="text-sm text-muted-foreground">
                      {parsing ? "Parsing your resume..." : "Uploading..."}
                    </p>
                  </div>
                ) : resume ? (
                  <div className="flex flex-col items-center gap-2">
                    <Badge variant="secondary">{resume.filename}</Badge>
                    <p className="text-xs text-muted-foreground">
                      Click to upload a different file
                    </p>
                  </div>
                ) : (
                  <div className="flex flex-col items-center gap-2">
                    <Upload className="h-8 w-8 text-muted-foreground" />
                    <p className="text-sm text-muted-foreground">
                      Drop your resume here or click to browse
                    </p>
                    <p className="text-xs text-muted-foreground">
                      PDF or DOCX, up to 5 MB
                    </p>
                  </div>
                )}
              </div>

              {/* Links */}
              <div className="space-y-3">
                <div>
                  <Label htmlFor="linkedin">LinkedIn URL</Label>
                  <Input
                    id="linkedin"
                    placeholder="https://linkedin.com/in/..."
                    value={linkedinUrl}
                    onChange={(e) => setLinkedinUrl(e.target.value)}
                  />
                </div>
                <div>
                  <Label htmlFor="github">GitHub URL</Label>
                  <Input
                    id="github"
                    placeholder="https://github.com/..."
                    value={githubUrl}
                    onChange={(e) => setGithubUrl(e.target.value)}
                  />
                </div>
                <div>
                  <Label htmlFor="portfolio">Portfolio URL</Label>
                  <Input
                    id="portfolio"
                    placeholder="https://..."
                    value={portfolioUrl}
                    onChange={(e) => setPortfolioUrl(e.target.value)}
                  />
                </div>
              </div>

              {/* LinkedIn text import */}
              <Accordion>
                <AccordionItem value="linkedin-import">
                  <AccordionTrigger className="text-sm">
                    Import LinkedIn data (paste text)
                  </AccordionTrigger>
                  <AccordionContent className="space-y-2">
                    <Textarea
                      placeholder="Paste your LinkedIn profile text here..."
                      rows={4}
                      value={linkedinText}
                      onChange={(e) => setLinkedinText(e.target.value)}
                    />
                    <Button
                      size="sm"
                      onClick={handleImportLinkedin}
                      disabled={!linkedinText.trim() || importingLinkedin}
                    >
                      {importingLinkedin && (
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      )}
                      Import
                    </Button>
                  </AccordionContent>
                </AccordionItem>
              </Accordion>

              <div className="flex justify-end">
                <Button
                  onClick={goToStep2}
                  disabled={!resume || uploading || parsing || loadingProfile}
                >
                  {loadingProfile && (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  )}
                  Next
                  <ChevronRight className="ml-1 h-4 w-4" />
                </Button>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Step 2 */}
        {step === 1 && profile && (
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle>Review your profile</CardTitle>
              <Button size="sm" variant="outline" onClick={confirmAll}>
                Confirm all
              </Button>
            </CardHeader>
            <CardContent className="space-y-6">
              {/* Basic info */}
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <Label>Full name</Label>
                  <Input
                    value={profile.full_name ?? ""}
                    onChange={(e) =>
                      setProfile({ ...profile, full_name: e.target.value })
                    }
                  />
                </div>
                <div>
                  <Label>Headline</Label>
                  <Input
                    value={profile.headline ?? ""}
                    onChange={(e) =>
                      setProfile({ ...profile, headline: e.target.value })
                    }
                  />
                </div>
              </div>
              <div>
                <Label>Summary</Label>
                <Textarea
                  rows={3}
                  value={profile.summary ?? ""}
                  onChange={(e) =>
                    setProfile({ ...profile, summary: e.target.value })
                  }
                />
              </div>

              {/* Skills */}
              <div>
                <Label className="mb-2 block">Skills</Label>
                <div className="flex flex-wrap gap-1.5 mb-2">
                  {profile.skills.map((s) => (
                    <Badge
                      key={s.id}
                      variant={s.confirmed ? "default" : "outline"}
                      className="gap-1 cursor-default"
                    >
                      {s.label}
                      {s.source && (
                        <span className="text-[10px] opacity-60">
                          {s.source}
                        </span>
                      )}
                      {!s.confirmed && (
                        <button
                          className="text-[10px] underline ml-1"
                          onClick={() => confirmItem(s.id)}
                        >
                          confirm
                        </button>
                      )}
                      <button onClick={() => removeSkill(s.label)}>
                        <X className="h-3 w-3" />
                      </button>
                    </Badge>
                  ))}
                </div>
                <div className="flex gap-2">
                  <Input
                    placeholder="Add a skill..."
                    value={newSkill}
                    onChange={(e) => setNewSkill(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        addSkill();
                      }
                    }}
                  />
                  <Button size="sm" onClick={addSkill}>
                    Add
                  </Button>
                </div>
              </div>

              {/* Experience */}
              <ItemSection
                title="Experience"
                items={profile.experience}
                onConfirm={confirmItem}
              />

              {/* Education */}
              <ItemSection
                title="Education"
                items={profile.education}
                onConfirm={confirmItem}
              />

              {/* Projects */}
              {profile.projects.length > 0 && (
                <ItemSection
                  title="Projects"
                  items={profile.projects}
                  onConfirm={confirmItem}
                />
              )}

              <div className="flex justify-between">
                <Button variant="outline" onClick={() => setStep(0)}>
                  <ChevronLeft className="mr-1 h-4 w-4" />
                  Back
                </Button>
                <Button onClick={saveProfile} disabled={saving}>
                  {saving && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                  Next
                  <ChevronRight className="ml-1 h-4 w-4" />
                </Button>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Step 3 */}
        {step === 2 && (
          <Card>
            <CardHeader>
              <CardTitle>Set your preferences</CardTitle>
            </CardHeader>
            <CardContent className="space-y-6">
              {/* Target roles */}
              <div>
                <Label className="mb-2 block">Target roles</Label>
                <div className="flex flex-wrap gap-1.5 mb-2">
                  {roles.map((r) => (
                    <Badge key={r} variant="secondary" className="gap-1">
                      {r}
                      <button
                        onClick={() =>
                          setRoles((prev) => prev.filter((x) => x !== r))
                        }
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </Badge>
                  ))}
                </div>
                <Input
                  placeholder="Type a role and press Enter..."
                  value={roleInput}
                  onChange={(e) => setRoleInput(e.target.value)}
                  onKeyDown={(e) =>
                    handleChipKeyDown(e, roleInput, setRoles, setRoleInput)
                  }
                />
              </div>

              {/* Locations */}
              <div>
                <Label className="mb-2 block">Preferred locations</Label>
                <div className="flex flex-wrap gap-1.5 mb-2">
                  {locations.map((l) => (
                    <Badge key={l} variant="secondary" className="gap-1">
                      {l}
                      <button
                        onClick={() =>
                          setLocations((prev) => prev.filter((x) => x !== l))
                        }
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </Badge>
                  ))}
                </div>
                <Input
                  placeholder="Type a city and press Enter..."
                  value={locationInput}
                  onChange={(e) => setLocationInput(e.target.value)}
                  onKeyDown={(e) =>
                    handleChipKeyDown(
                      e,
                      locationInput,
                      setLocations,
                      setLocationInput,
                    )
                  }
                />
              </div>

              {/* Remote */}
              <div>
                <Label className="mb-2 block">Remote preference</Label>
                <Select value={remote} onValueChange={(v: string | null) => v != null && setRemote(v)}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {REMOTE_OPTIONS.map((o) => (
                      <SelectItem key={o.value} value={o.value}>
                        {o.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {/* Employment types */}
              <div>
                <Label className="mb-2 block">Employment types</Label>
                <div className="flex flex-wrap gap-4">
                  {EMP_TYPES.map((t) => (
                    <label key={t.value} className="flex items-center gap-2">
                      <Checkbox
                        checked={empTypes.includes(t.value)}
                        onCheckedChange={(checked) =>
                          setEmpTypes((prev) =>
                            checked
                              ? [...prev, t.value]
                              : prev.filter((x) => x !== t.value),
                          )
                        }
                      />
                      <span className="text-sm">{t.label}</span>
                    </label>
                  ))}
                </div>
              </div>

              {/* Level */}
              <div>
                <Label className="mb-2 block">Experience level</Label>
                <Select value={level} onValueChange={(v: string | null) => v != null && setLevel(v)}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {LEVELS.map((l) => (
                      <SelectItem key={l} value={l}>
                        {l.charAt(0).toUpperCase() + l.slice(1)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {/* Salary */}
              <div>
                <Label htmlFor="salary">
                  Minimum salary expectation (optional)
                </Label>
                <Input
                  id="salary"
                  type="number"
                  placeholder="e.g. 80000"
                  value={salary}
                  onChange={(e) => setSalary(e.target.value)}
                />
              </div>

              <div className="flex justify-between">
                <Button variant="outline" onClick={() => setStep(1)}>
                  <ChevronLeft className="mr-1 h-4 w-4" />
                  Back
                </Button>
                <Button onClick={handleFinish} disabled={submitting}>
                  {submitting ? (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  ) : (
                    <Rocket className="mr-2 h-4 w-4" />
                  )}
                  Find jobs
                </Button>
              </div>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}

function ItemSection({
  title,
  items,
  onConfirm,
}: {
  title: string;
  items: ProfileItem[];
  onConfirm: (id: string) => void;
}) {
  if (!items.length) return null;
  return (
    <div>
      <Label className="mb-2 block">{title}</Label>
      <div className="space-y-2">
        {items.map((item) => (
          <div
            key={item.id}
            className="flex items-start justify-between gap-2 p-2 rounded border text-sm"
          >
            <div className="min-w-0">
              <p className="font-medium">{item.label}</p>
              {item.detail && (
                <p className="text-muted-foreground text-xs">{item.detail}</p>
              )}
            </div>
            <div className="flex items-center gap-1 shrink-0">
              {item.source && (
                <Badge variant="outline" className="text-[10px]">
                  {item.source}
                </Badge>
              )}
              {!item.confirmed && (
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-6 text-xs"
                  onClick={() => onConfirm(item.id)}
                >
                  Confirm
                </Button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
