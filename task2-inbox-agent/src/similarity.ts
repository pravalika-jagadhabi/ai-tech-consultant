/** "Without changing" is defined here, in one place: word-level edit ratio after normalising case, punctuation and whitespace.
 *  ratio 0 => unchanged. Any word added, removed or replaced counts as a change. */
export const normalize = (t: string): string[] => t.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean);

export function editRatio(a: string, b: string): number {
  const x = normalize(a), y = normalize(b);
  if (x.length === 0 && y.length === 0) return 0;
  let prev = Array.from({ length: y.length + 1 }, (_, j) => j);
  for (let i = 1; i <= x.length; i++) {
    const cur = [i];
    for (let j = 1; j <= y.length; j++) {
      cur[j] = Math.min((prev[j] ?? 0) + 1, (cur[j - 1] ?? 0) + 1, (prev[j - 1] ?? 0) + (x[i - 1] === y[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return (prev[y.length] ?? 0) / Math.max(x.length, y.length);
}
export const UNCHANGED_THRESHOLD = 0;
export const wordCount = (t: string): number => normalize(t).length;
