import { NativeSelect } from "@/components/ui/input";

export const FOLLOW_UP_CHOICES = [
  { value: "", label: "No follow-up" },
  { value: "3", label: "In 3 days" },
  { value: "7", label: "In 7 days" },
  { value: "14", label: "In 14 days" },
] as const;

export function followUpIso(days: string): string | null {
  const n = Number(days);
  if (!n) return null;
  const d = new Date();
  d.setDate(d.getDate() + n);
  d.setHours(10, 0, 0, 0);
  return d.toISOString();
}

export function FollowUpSelect({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  return (
    <NativeSelect id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      {FOLLOW_UP_CHOICES.map((c) => (
        <option key={c.value} value={c.value}>
          {c.label}
        </option>
      ))}
    </NativeSelect>
  );
}
