"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Logo } from "@/components/logo";
import { api, errorMessage } from "@/lib/api";
import { addSkill, confirmItems, itemViews, LIST_SECTIONS, removeItem, type ItemView } from "@/lib/profile-items";
import { humanize } from "@/lib/format";
import { JobPreferences } from "@/components/job-preferences";
import { toast } from "sonner";
import { useAuth } from "@/lib/providers";
import type { Profile, ProfileImport, Resume } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Upload, X, Loader2, ChevronRight, ChevronLeft, Search } from "lucide-react";

const STEPS = ["Your resume", "Review", "What you want"] as const;

export default function OnboardingPage() {
  const router = useRouter();
  const { user, loading } = useAuth();
  const [step, setStep] = useState(0);
  const [resume, setResume] = useState<Resume | null>(null);
  const [busy, setBusy] = useState<"upload" | "linkedin" | "next" | "save" | "finish" | null>(null);
  const [linkedinUrl, setLinkedinUrl] = useState("");
  const [githubUrl, setGithubUrl] = useState("");
  const [portfolioUrl, setPortfolioUrl] = useState("");
  const [linkedinText, setLinkedinText] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [newSkill, setNewSkill] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);

  /** Run one step's work with a spinner; on failure say why and stay on the step. */
  const run = async (name: NonNullable<typeof busy>, work: () => Promise<void>) => {
    setBusy(name);
    try {
      await work();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  const handleUpload = (file: File) =>
    run("upload", async () => {
      const fd = new FormData();
      fd.append("file", file);
      const uploaded = await api.upload<Resume>("/resumes", fd);
      await api.post<Profile>(`/profile/from-resume/${uploaded.id}`);
      setResume(uploaded);
    });

  const importLinkedin = () =>
    run("linkedin", async () => {
      await api.post<ProfileImport>("/profile/imports/linkedin-text", { text: linkedinText });
      setLinkedinText("");
      toast.success("Imported. You can review it in the next step.");
    });

  const goToReview = () =>
    run("next", async () => {
      let p = await api.get<Profile>("/profile");
      if (linkedinUrl || githubUrl || portfolioUrl) {
        // PUT replaces the whole profile, so send the current one with the links added.
        p = await api.put<Profile>("/profile", {
          ...p,
          linkedin_url: linkedinUrl || p.linkedin_url,
          github_url: githubUrl || p.github_url,
          portfolio_url: portfolioUrl || p.portfolio_url,
        });
        // These run in the background worker; failing to queue one must not block onboarding.
        if (githubUrl) await api.post("/profile/imports/github", { url: p.github_url }).catch(() => {});
        if (portfolioUrl) await api.post("/profile/imports/portfolio", { url: p.portfolio_url }).catch(() => {});
      }
      setProfile(p);
      setStep(1);
    });

  const saveReview = () =>
    run("save", async () => {
      setProfile(await api.put<Profile>("/profile", profile));
      setStep(2);
    });

  const finish = () =>
    run("finish", async () => {
      await api.put<Profile>("/profile", profile);
      // Matches against stored jobs are ready now; discovery only looks for more.
      await api.post("/discovery/start").catch(() => {});
      router.push("/app/jobs");
    });

  const commitSkill = () => {
    if (profile) setProfile(addSkill(profile, newSkill));
    setNewSkill("");
  };

  if (!user) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  return (
    <div className="min-h-dvh">
      <header className="bg-sidebar text-sidebar-accent-foreground">
        <div className="mx-auto flex h-16 max-w-2xl items-center justify-between px-4">
          <Logo />
          <Link href="/app" className="text-sm text-sidebar-foreground hover:text-sidebar-accent-foreground">
            Skip for now
          </Link>
        </div>
      </header>
      <div className="mx-auto max-w-2xl px-4 py-8">
        <ol className="mb-8 grid grid-cols-3 gap-2">
          {STEPS.map((label, i) => (
            <li key={label} aria-current={i === step ? "step" : undefined}>
              <div className={`h-1 rounded-full ${i <= step ? "bg-signal" : "bg-foreground/12"}`} />
              <p className={`mt-2 text-sm ${i === step ? "font-semibold" : "text-muted-foreground"}`}>{label}</p>
            </li>
          ))}
        </ol>

        {/* Step 1 */}
        {step === 0 && (
          <Card>
            <CardHeader>
              <CardTitle className="text-2xl font-bold [font-stretch:112%]">Start with your resume</CardTitle>
            </CardHeader>
            <CardContent className="space-y-6">
              {/* File upload */}
              <div
                className="rounded-lg border-2 border-dashed border-input bg-background p-10 text-center cursor-pointer hover:border-signal transition-colors"
                role="button"
                tabIndex={0}
                aria-label="Upload resume"
                onClick={() => fileRef.current?.click()}
                onKeyDown={(e) => e.key === "Enter" && fileRef.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const f = e.dataTransfer.files[0];
                  if (f) handleUpload(f);
                }}
              >
                <input
                  ref={fileRef}
                  type="file"
                  className="hidden"
                  accept=".pdf,.docx"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUpload(f);
                    e.target.value = "";
                  }}
                />
                {busy === "upload" ? (
                  <div className="flex flex-col items-center gap-2">
                    <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
                    <p className="text-sm text-muted-foreground">Reading your resume…</p>
                  </div>
                ) : resume ? (
                  <div className="flex flex-col items-center gap-2">
                    <Badge variant="secondary">{resume.filename}</Badge>
                    <p className="text-xs text-muted-foreground">Click to upload a different file</p>
                  </div>
                ) : (
                  <div className="flex flex-col items-center gap-2">
                    <Upload className="h-8 w-8 text-muted-foreground" />
                    <p className="text-sm text-muted-foreground">Drop your resume here or click to browse</p>
                    <p className="text-xs text-muted-foreground">PDF or DOCX, up to 5 MB</p>
                  </div>
                )}
              </div>

              {/* Links */}
              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="linkedin">LinkedIn URL</Label>
                  <Input
                    id="linkedin"
                    placeholder="https://linkedin.com/in/..."
                    value={linkedinUrl}
                    onChange={(e) => setLinkedinUrl(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="github">GitHub URL</Label>
                  <Input
                    id="github"
                    placeholder="https://github.com/..."
                    value={githubUrl}
                    onChange={(e) => setGithubUrl(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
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
                  <AccordionTrigger className="text-sm">Import LinkedIn data (paste text)</AccordionTrigger>
                  <AccordionContent className="space-y-2">
                    <Textarea
                      placeholder="Paste your LinkedIn profile text here..."
                      rows={4}
                      value={linkedinText}
                      onChange={(e) => setLinkedinText(e.target.value)}
                    />
                    <Button
                      size="sm"
                      onClick={importLinkedin}
                      disabled={linkedinText.trim().length < 20 || busy !== null}
                    >
                      {busy === "linkedin" && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                      Import
                    </Button>
                  </AccordionContent>
                </AccordionItem>
              </Accordion>

              <div className="flex justify-end">
                <Button onClick={goToReview} disabled={busy !== null}>
                  {busy === "next" && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                  {resume ? "Next" : "Continue without a resume"}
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
              <CardTitle className="text-2xl font-bold [font-stretch:112%]">Check what we found</CardTitle>
              <Button size="sm" variant="outline" onClick={() => setProfile(confirmItems(profile))}>
                Confirm all
              </Button>
            </CardHeader>
            <CardContent className="space-y-6">
              {/* Basic info */}
              <div className="grid gap-3 sm:grid-cols-2">
                {(
                  [
                    ["full_name", "Full name"],
                    ["email", "Email"],
                    ["phone", "Phone"],
                    ["location", "Location"],
                  ] as const
                ).map(([key, label]) => (
                  <div key={key} className="space-y-1">
                    <Label htmlFor={key}>{label}</Label>
                    <Input
                      id={key}
                      value={profile[key] ?? ""}
                      onChange={(e) => setProfile({ ...profile, [key]: e.target.value || null })}
                    />
                  </div>
                ))}
              </div>

              {/* Skills */}
              <div>
                <Label className="mb-2 block">Skills</Label>
                <div className="flex flex-wrap gap-1.5 mb-2">
                  {itemViews(profile, "skills").map((s) => (
                    <Badge
                      key={s.id}
                      variant={s.confirmed ? "secondary" : "outline"}
                      className="h-7 gap-1.5 px-2.5 text-[0.8125rem]"
                    >
                      {s.label}
                      {!s.confirmed && (
                        <button
                          className="text-[10px] underline ml-1"
                          onClick={() => setProfile(confirmItems(profile, s.id))}
                        >
                          confirm
                        </button>
                      )}
                      <button
                        aria-label={`Remove ${s.label}`}
                        onClick={() => setProfile(removeItem(profile, "skills", s.id))}
                      >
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
                        commitSkill();
                      }
                    }}
                  />
                  <Button size="sm" onClick={commitSkill}>
                    Add
                  </Button>
                </div>
              </div>

              {LIST_SECTIONS.map(({ key, label }) => (
                <ItemSection
                  key={key}
                  title={label}
                  items={itemViews(profile, key)}
                  onConfirm={(id) => setProfile(confirmItems(profile, id))}
                  onRemove={(id) => setProfile(removeItem(profile, key, id))}
                />
              ))}

              <div className="flex justify-between">
                <Button variant="outline" onClick={() => setStep(0)}>
                  <ChevronLeft className="mr-1 h-4 w-4" />
                  Back
                </Button>
                <Button onClick={saveReview} disabled={busy !== null}>
                  {busy === "save" && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                  Next
                  <ChevronRight className="ml-1 h-4 w-4" />
                </Button>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Step 3 */}
        {step === 2 && profile && (
          <Card>
            <CardHeader>
              <CardTitle className="text-2xl font-bold [font-stretch:112%]">What are you looking for?</CardTitle>
            </CardHeader>
            <CardContent className="space-y-6">
              <JobPreferences profile={profile} onChange={setProfile} />

              <div className="flex justify-between">
                <Button variant="outline" onClick={() => setStep(1)}>
                  <ChevronLeft className="mr-1 h-4 w-4" />
                  Back
                </Button>
                <Button variant="signal" onClick={finish} disabled={busy !== null || !profile.target_roles.length}>
                  {busy === "finish" ? (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  ) : (
                    <Search className="mr-2 h-4 w-4" />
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
  onRemove,
}: {
  title: string;
  items: ItemView[];
  onConfirm: (id: string) => void;
  onRemove: (id: string) => void;
}) {
  if (!items.length) return null;
  return (
    <div>
      <Label className="mb-2 block">{title}</Label>
      <div className="space-y-2">
        {items.map((item) => (
          <div key={item.id} className="flex items-start justify-between gap-2 border-b py-2.5 text-sm last:border-0">
            <div className="min-w-0">
              <p className="font-medium">{item.label}</p>
              {item.detail && <p className="text-muted-foreground text-xs">{item.detail}</p>}
            </div>
            <div className="flex items-center gap-1 shrink-0">
              {item.source && (
                <Badge variant="outline" className="text-[10px]">
                  {humanize(item.source)}
                </Badge>
              )}
              {!item.confirmed && (
                <Button size="sm" variant="ghost" className="h-6 text-xs" onClick={() => onConfirm(item.id)}>
                  Confirm
                </Button>
              )}
              <button aria-label={`Remove ${item.label}`} onClick={() => onRemove(item.id)}>
                <X className="h-3 w-3" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
