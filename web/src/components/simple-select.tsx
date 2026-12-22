"use client";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

/** Select that shows option labels (base-ui renders the raw value unless it is given `items`). */
export function SimpleSelect<T extends string>({
  value,
  onChange,
  options,
  placeholder,
  className = "w-full",
  label,
}: {
  value: T | null | undefined;
  onChange: (value: T) => void;
  options: { value: T; label: string }[];
  placeholder?: string;
  className?: string;
  label?: string;
}) {
  return (
    <Select items={options} value={value || null} onValueChange={(v) => v != null && onChange(v as T)}>
      <SelectTrigger className={className} aria-label={label}>
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent>
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value}>
            {o.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
