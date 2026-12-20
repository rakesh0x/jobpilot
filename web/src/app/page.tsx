"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/providers";
import { Button } from "@/components/ui/button";
import { Search, Layers, FileText, BarChart3 } from "lucide-react";
import Link from "next/link";

const features = [
  {
    icon: Search,
    title: "Smart Matching",
    desc: "AI-powered scoring explains why each job fits your skills, experience, and preferences.",
  },
  {
    icon: Layers,
    title: "10+ Sources",
    desc: "Greenhouse, Lever, Ashby, YC, HN, Remotive, and more — aggregated and deduplicated automatically.",
  },
  {
    icon: FileText,
    title: "Application Prep",
    desc: "Tailored resume, cover letter, and answers generated from your confirmed profile — download as DOCX or PDF.",
  },
  {
    icon: BarChart3,
    title: "Job Tracker",
    desc: "Track every application from interested to offer with a full event history and follow-up reminders.",
  },
];

export default function LandingPage() {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && user) router.replace("/app");
  }, [loading, user, router]);

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="animate-spin h-8 w-8 border-4 border-primary border-t-transparent rounded-full" />
      </div>
    );
  }

  if (user) return null;

  return (
    <div className="flex flex-col min-h-screen">
      <header className="border-b">
        <div className="max-w-6xl mx-auto px-4 h-14 flex items-center justify-between">
          <span className="text-lg font-semibold">JobPilot</span>
          <Link href="/login">
            <Button variant="ghost" size="sm">
              Sign in
            </Button>
          </Link>
        </div>
      </header>

      <main className="flex-1 flex flex-col items-center justify-center px-4 py-16">
        <div className="max-w-2xl text-center space-y-6">
          <h1 className="text-4xl sm:text-5xl font-bold tracking-tight">
            AI-powered job discovery
          </h1>
          <p className="text-lg text-muted-foreground max-w-lg mx-auto">
            Upload your resume once, set your preferences, and get a continuously
            updated, ranked feed of real job openings — with application prep and
            tracking built in.
          </p>
          <div className="flex flex-col sm:flex-row gap-3 justify-center">
            <Link href="/login?mode=register">
              <Button size="lg" className="w-full sm:w-auto">
                Get started
              </Button>
            </Link>
            <Link href="/login">
              <Button size="lg" variant="outline" className="w-full sm:w-auto">
                Sign in
              </Button>
            </Link>
          </div>
        </div>

        <div className="grid sm:grid-cols-2 gap-6 max-w-3xl mt-20 w-full">
          {features.map((f) => (
            <div
              key={f.title}
              className="rounded-lg border bg-card p-6 space-y-2"
            >
              <f.icon className="h-6 w-6 text-muted-foreground" />
              <h3 className="font-semibold">{f.title}</h3>
              <p className="text-sm text-muted-foreground">{f.desc}</p>
            </div>
          ))}
        </div>
      </main>

      <footer className="border-t py-6 text-center text-xs text-muted-foreground">
        JobPilot — open-source job discovery platform
      </footer>
    </div>
  );
}
