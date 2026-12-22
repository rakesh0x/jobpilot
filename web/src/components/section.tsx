/** A titled block of a long form: label on the left, fields on the right. */
export function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="grid gap-4 border-t py-8 md:grid-cols-[13rem_1fr] md:gap-10">
      <div>
        <h2 className="font-semibold">{title}</h2>
        {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

export function PageHeader({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <header className="sticky top-0 z-20 -mx-4 flex min-h-16 items-center justify-between gap-4 bg-background/95 px-4 py-3 backdrop-blur-sm md:-mx-8 md:px-8">
      <h1 className="text-2xl font-bold">{title}</h1>
      {children}
    </header>
  );
}
