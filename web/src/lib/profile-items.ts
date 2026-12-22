import type { Profile } from "./types";

export type ItemField = "skills" | "experience" | "education" | "projects" | "certifications" | "achievements";

export const LIST_SECTIONS: { key: Exclude<ItemField, "skills">; label: string }[] = [
  { key: "experience", label: "Experience" },
  { key: "education", label: "Education" },
  { key: "projects", label: "Projects" },
  { key: "certifications", label: "Certifications" },
  { key: "achievements", label: "Achievements" },
];

export interface ItemView {
  id: string;
  label: string;
  detail: string;
  source: string;
  confirmed: boolean;
}

const join = (parts: (string | null | undefined)[], sep = " · ") => parts.filter(Boolean).join(sep);

/** One display shape for the differently shaped profile items. */
export function itemViews(profile: Profile, field: ItemField): ItemView[] {
  const base = (i: { id?: string | null; source: string; confirmed: boolean }) => ({
    id: i.id ?? "",
    source: i.source,
    confirmed: i.confirmed,
  });
  switch (field) {
    case "skills":
      return profile.skills.map((i) => ({ ...base(i), label: i.name, detail: "" }));
    case "experience":
      return profile.experience.map((i) => ({
        ...base(i),
        label: join([i.title, i.company], " at "),
        detail: join([join([i.start, i.end], " – "), i.description]),
      }));
    case "education":
      return profile.education.map((i) => ({
        ...base(i),
        label: i.institution,
        detail: join([i.degree, i.field, join([i.start, i.end], " – ")]),
      }));
    case "projects":
      return profile.projects.map((i) => ({
        ...base(i),
        label: i.name,
        detail: join([i.description === i.name ? null : i.description, i.skills.join(", ")]),
      }));
    case "certifications":
      return profile.certifications.map((i) => ({ ...base(i), label: i.name, detail: join([i.issuer, i.year]) }));
    case "achievements":
      return profile.achievements.map((i) => ({ ...base(i), label: i.title, detail: i.description ?? "" }));
  }
}

export function confirmItems(profile: Profile, id?: string): Profile {
  const next = { ...profile };
  const mark = <T extends { id?: string | null; confirmed: boolean }>(items: T[]) =>
    items.map((i) => (id === undefined || i.id === id ? { ...i, confirmed: true } : i));
  next.skills = mark(profile.skills);
  next.experience = mark(profile.experience);
  next.education = mark(profile.education);
  next.projects = mark(profile.projects);
  next.certifications = mark(profile.certifications);
  next.achievements = mark(profile.achievements);
  return next;
}

export function removeItem(profile: Profile, field: ItemField, id: string): Profile {
  return { ...profile, [field]: profile[field].filter((i) => i.id !== id) };
}

export function addSkill(profile: Profile, name: string): Profile {
  const value = name.trim();
  if (!value || profile.skills.some((s) => s.name.toLowerCase() === value.toLowerCase())) return profile;
  const id = Math.random().toString(36).slice(2, 14);
  return { ...profile, skills: [...profile.skills, { id, name: value, source: "manual", confirmed: true }] };
}
