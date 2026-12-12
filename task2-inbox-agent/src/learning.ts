import { draftReply } from "./drafter.js";
import type { Llm } from "./llm.js";
import { normalize, wordCount } from "./similarity.js";
import type { Category, Classification, Email, Interaction, KnowledgeResult, Rule, State } from "./types.js";

const sentences = (t: string): string[] => t.split(/\n+/).flatMap((l) => l.split(/(?<=[.!?])\s+/)).map((s) => s.trim()).filter((s) => s.length > 15);
const norm = (s: string): string => normalize(s).join(" ");

/** Mine human edits for repeated corrections. Needs >=3 independent edits before proposing anything. */
export function proposeRules(state: State, minEvidence = 3): Omit<Rule, "id" | "version" | "active" | "createdAt">[] {
  const used = new Set(state.rules.flatMap((r) => r.evidence));
  const edited = state.interactions.filter((i) => i.status === "sent" && !i.autoSent && i.decision?.action === "edit" && i.decision.finalText && !used.has(i.id));
  const out: Omit<Rule, "id" | "version" | "active" | "createdAt">[] = [];
  for (const cat of new Set(edited.map((i) => i.classification.category))) {
    const group = edited.filter((i) => i.classification.category === cat);
    const removed = new Map<string, { raw: string; ids: string[] }>();
    for (const it of group) {
      const keep = new Set(sentences(it.decision!.finalText!).map(norm));
      for (const s of sentences(it.draft)) if (!keep.has(norm(s))) {
        const e = removed.get(norm(s)) ?? { raw: s, ids: [] }; e.ids.push(it.id); removed.set(norm(s), e);
      }
    }
    for (const { raw, ids } of removed.values()) if (ids.length >= minEvidence) out.push({ kind: "avoid_phrase", text: raw.slice(0, 160), category: cat, evidence: ids });
    const shorter = group.filter((i) => wordCount(i.decision!.finalText!) < 0.8 * wordCount(i.draft));
    if (shorter.length >= minEvidence) {
      const avg = shorter.reduce((a, i) => a + wordCount(i.decision!.finalText!), 0) / shorter.length;
      out.push({ kind: "style", text: `Keep replies under ${Math.round(avg * 1.1)} words.`, category: cat, evidence: shorter.map((i) => i.id) });
    }
  }
  return out;
}

export interface RegressionCase { email: Email; cls: Classification; kb: KnowledgeResult }
async function measure(cases: RegressionCase[], rules: Rule[], llm: Llm, phrase?: string) {
  let violations = 0, words = 0, hits = 0;
  for (const c of cases) {
    const d = await draftReply(c.email, c.cls, c.kb, rules, llm);
    violations += d.violations.length; words += wordCount(d.reply);
    if (phrase && norm(d.reply).includes(norm(phrase))) hits++;
  }
  return { violations, words: words / Math.max(cases.length, 1), hits };
}

/** Gate: a learned rule goes live only if, on a frozen regression set, it adds no policy violations and does not make
 *  the targeted metric worse. Rejected candidates are kept (inactive) for audit. */
export async function gateAndActivate(state: State, cand: Omit<Rule, "id" | "version" | "active" | "createdAt">, cases: RegressionCase[], llm: Llm): Promise<Rule> {
  const scoped = cases.filter((c) => cand.category === "*" || c.cls.category === cand.category);
  const base = state.rules.filter((r) => r.active);
  const draft: Rule = { ...cand, id: `rule-${state.rules.length + 1}`, version: state.promptVersion + 1, active: true, createdAt: new Date().toISOString() };
  const before = await measure(scoped, base, llm, cand.kind === "avoid_phrase" ? cand.text : undefined);
  const after = await measure(scoped, [...base, draft], llm, cand.kind === "avoid_phrase" ? cand.text : undefined);
  const targetBefore = cand.kind === "avoid_phrase" ? before.hits : before.words;
  const targetAfter = cand.kind === "avoid_phrase" ? after.hits : after.words;
  const ok = after.violations <= before.violations && targetAfter <= targetBefore;
  draft.regression = { before: targetBefore, after: targetAfter, ok };
  draft.active = ok;
  if (ok) state.promptVersion += 1;
  state.rules.push(draft);
  return draft;
}

export function rollbackLastRule(state: State): Rule | null {
  const last = [...state.rules].reverse().find((r) => r.active);
  if (!last) return null;
  last.active = false; state.promptVersion += 1;
  return last;
}
export type { Category, Interaction };
