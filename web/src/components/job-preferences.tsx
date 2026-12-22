"use client";

import { ChipInput } from "@/components/chip-input";
import { SimpleSelect } from "@/components/simple-select";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EMPLOYMENT_OPTIONS, LEVEL_OPTIONS, REMOTE_OPTIONS, type Profile } from "@/lib/types";

/** What the user is looking for. Stored on the profile, because matching reads it from there. */
export function JobPreferences({ profile, onChange }: { profile: Profile; onChange: (p: Profile) => void }) {
  const set = (patch: Partial<Profile>) => onChange({ ...profile, ...patch });
  return (
    <div className="space-y-6">
      <ChipInput
        label="Target roles"
        values={profile.target_roles}
        onChange={(target_roles) => set({ target_roles })}
        placeholder="e.g. Backend Engineer, then Enter"
      />
      <ChipInput
        label="Preferred locations"
        values={profile.preferred_locations}
        onChange={(preferred_locations) => set({ preferred_locations })}
        placeholder="e.g. Bengaluru, then Enter"
      />
      <div className="space-y-2">
        <Label>Employment types</Label>
        <div className="flex flex-wrap gap-4">
          {EMPLOYMENT_OPTIONS.map((t) => (
            <label key={t.value} className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={profile.employment_types.includes(t.value)}
                onCheckedChange={(checked) =>
                  set({
                    employment_types: checked
                      ? [...profile.employment_types, t.value]
                      : profile.employment_types.filter((x) => x !== t.value),
                  })
                }
              />
              {t.label}
            </label>
          ))}
        </div>
        <p className="text-xs text-muted-foreground">Leave all unchecked to accept any type.</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-2">
          <Label>Remote preference</Label>
          <SimpleSelect
            label="Remote preference"
            value={profile.remote_pref}
            onChange={(remote_pref) => set({ remote_pref })}
            options={REMOTE_OPTIONS}
            placeholder="Any"
          />
        </div>
        <div className="space-y-2">
          <Label>Experience level</Label>
          <SimpleSelect
            label="Experience level"
            value={profile.experience_level}
            onChange={(experience_level) => set({ experience_level })}
            options={LEVEL_OPTIONS}
            placeholder="Select a level"
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="years">Years of experience</Label>
          <Input
            id="years"
            type="number"
            min={0}
            max={70}
            step={0.5}
            value={profile.years_experience ?? ""}
            onChange={(e) => set({ years_experience: e.target.value ? Number(e.target.value) : null })}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="salary">Minimum salary (optional)</Label>
          <Input
            id="salary"
            type="number"
            min={0}
            value={profile.salary_min ?? ""}
            onChange={(e) => set({ salary_min: e.target.value ? Number(e.target.value) : null })}
          />
        </div>
      </div>
    </div>
  );
}
