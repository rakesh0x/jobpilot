"use client";

import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ExampleMatch } from "@/components/example-match";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { SOURCE_NAMES } from "@/lib/format";
import { useAuth } from "@/lib/providers";

const POINTS = [
  {
    title: "A score you can argue with",
    text: "Each job shows what matched, what is missing and how much every part counted. Disagree? Change the weights.",
  },
  {
    title: "One feed, no duplicates",
    text: "The same opening on three boards appears once, and listings that have closed drop out.",
  },
  {
    title: "Everything about an application together",
    text: "Write a resume and cover letter for the job, export them to Word or PDF, and keep notes, dates and status beside them.",
  },
  {
    title: "You press apply",
    text: "JobPilot never submits an application or messages anyone for you.",
  },
];

// Sources that work without an API key.
const BOARDS = Object.entries(SOURCE_NAMES)
  .filter(([key]) => !key.startsWith("tavily"))
  .map(([, name]) => name);

export default function LandingPage() {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && user) router.replace("/app");
  }, [loading, user, router]);

  return (
    <div className="min-h-dvh">
      <div className="bg-sidebar text-sidebar-accent-foreground">
        <header className="mx-auto flex h-16 max-w-6xl items-center justify-between px-5">
          <Logo />
          <div className="flex items-center gap-2">
            <ThemeToggle className="text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground" />
            <Link href="/login" className="rounded-md px-3 py-2 text-sm font-medium hover:bg-sidebar-accent">
              Sign in
            </Link>
          </div>
        </header>
        <div className="mx-auto grid max-w-6xl items-center gap-12 px-5 pt-12 pb-20 lg:grid-cols-[1fr_1.05fr] lg:pt-20 lg:pb-28">
          <div>
            <h1 className="text-[2.5rem] leading-[1.05] font-bold tracking-[-0.02em] sm:text-6xl">
              See which jobs fit you, and why.
            </h1>
            <p className="mt-6 max-w-md text-lg leading-relaxed text-sidebar-foreground">
              JobPilot gathers openings from {BOARDS.length} job boards and scores each one against your resume.
            </p>
            <Button
              variant="signal"
              size="lg"
              className="mt-8"
              render={<Link href="/login?mode=register" />}
              nativeButton={false}
            >
              Create a free account
            </Button>
          </div>
          <ExampleMatch />
        </div>
      </div>

      <main className="mx-auto max-w-6xl px-5 py-20">
        <dl className="grid gap-x-16 gap-y-10 sm:grid-cols-2">
          {POINTS.map((p) => (
            <div key={p.title} className="max-w-md">
              <dt className="text-xl font-bold [font-stretch:112%]">{p.title}</dt>
              <dd className="mt-2 leading-relaxed text-pretty text-muted-foreground">{p.text}</dd>
            </div>
          ))}
        </dl>
        <section className="mt-20 border-t pt-10">
          <h2 className="text-xl font-bold">Where the jobs come from</h2>
          <p className="mt-4 max-w-3xl text-lg leading-loose text-muted-foreground">{BOARDS.join(", ")}.</p>
        </section>
      </main>
    </div>
  );
}
