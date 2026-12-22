"use client";

import { Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { JobDetail } from "@/components/job-detail";

function Content() {
  const id = useSearchParams().get("id") ?? "";
  return <JobDetail id={id} />;
}

export default function JobDetailPage() {
  return (
    <div className="mx-auto max-w-5xl px-4 py-6 md:px-8">
      <Link
        href="/app/jobs"
        className="mb-5 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" />
        All jobs
      </Link>
      <Suspense>
        <Content />
      </Suspense>
    </div>
  );
}
