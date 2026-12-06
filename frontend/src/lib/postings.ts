/**
 * Interim (DEC-10.10): compact summary of where other postings with the same company and
 * title are listed. Mirrors backend domain/postings.py places_summary. It never replaces the
 * per-posting list, and it never says the postings are the same opening.
 */
export function placesSummary(places: string[], total?: number, maxPlaces = 3): string {
  const { parts, rest } = placesParts(places, total, maxPlaces);
  return [...parts, ...(rest > 0 ? [`+${rest} more`] : [])].join(", ");
}

/** The shown places and the count of postings not named, so a UI can keep the count visible. */
export function placesParts(places: string[], total?: number, maxPlaces = 3): { parts: string[]; rest: number } {
  const counts = new Map<string, number>();
  for (const p of places) counts.set(p, (counts.get(p) ?? 0) + 1);
  if (counts.size === 0) return { parts: [], rest: 0 };
  const shown = [...counts.entries()].slice(0, maxPlaces);
  const parts = shown.map(([p, n]) => (n === 1 ? p : `${p} ×${n}`));
  const rest = Math.max(total ?? 0, places.length) - shown.reduce((sum, [, n]) => sum + n, 0);
  return { parts, rest };
}
