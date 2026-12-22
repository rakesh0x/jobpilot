import { cn } from "@/lib/utils";

/** A heading needle inside a bezel: the same idea as the match gauge. */
export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2 text-[1.0625rem] font-bold [font-stretch:112%]", className)}>
      <svg viewBox="0 0 24 24" className="size-6" aria-hidden>
        <rect width="24" height="24" rx="6" className="fill-signal" />
        <path d="M17.6 5.2 13.4 18.6l-2.9-5.1-5.1-2.9z" className="fill-signal-foreground" />
      </svg>
      JobPilot
    </span>
  );
}
