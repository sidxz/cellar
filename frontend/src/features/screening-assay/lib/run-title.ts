const NOTE_MAX = 60;

/** `Run 2026-11-06 · Ada Lovelace · Second cassette`: the note's first line tells apart two
 *  runs of one day. */
export function runTitle(
  run: { run_date: string; notes?: string | null },
  scientist: string | null | undefined,
): string {
  const title = `Run ${run.run_date} · ${scientist || "Scientist unavailable"}`;
  const note = run.notes?.trim().split("\n")[0].trim();
  if (!note) return title;
  return `${title} · ${note.length > NOTE_MAX ? `${note.slice(0, NOTE_MAX - 1)}…` : note}`;
}
