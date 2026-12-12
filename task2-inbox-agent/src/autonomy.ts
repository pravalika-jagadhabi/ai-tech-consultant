import { NEVER_AUTO } from "./policy.js";
import type { Interaction, KnowledgeResult, State, CategoryState } from "./types.js";
import { UNCHANGED_THRESHOLD } from "./similarity.js";

/** "Same kind" = category + topic, where topic is the help-center article the answer was grounded in.
 *  (A how-to about logos and a how-to about SSL are different kinds: approving one says nothing about the other.) */
export const STREAK_TARGET = Number(process.env.INBOX_STREAK ?? 20);
export const AUTONOMY_ON = (process.env.INBOX_AUTONOMY ?? "on") === "on";

export function topicOf(kb: KnowledgeResult): string {
  const u = kb.status === "answered" ? kb.sources[0]?.url : undefined;
  if (!u) return "none";
  return (u.split("/").pop() ?? "none").replace(/\.html?$/, "").split("__").pop() ?? "none";
}
export const kindKey = (category: string, topic: string): string => `${category}:${topic}`;

export function kindState(state: State, key: string): CategoryState {
  return (state.kinds[key] ??= { streak: 0, eligible: false, autonomous: false, revokedReason: null, history: [] });
}

/** A draft counts toward the streak only if a human sent it with ZERO word changes and it was not flagged. */
export function countsAsUnchanged(it: Interaction): boolean {
  return it.status === "sent" && !it.autoSent && (it.editRatio ?? 1) <= UNCHANGED_THRESHOLD && it.violations.length === 0 && !it.forcedHuman;
}

export function recordHumanOutcome(state: State, it: Interaction): CategoryState {
  const key = it.topicKey;
  const ks = kindState(state, key);
  const ok = countsAsUnchanged(it);
  ks.history.push({ id: it.id, unchanged: ok });
  ks.streak = ok ? ks.streak + 1 : 0;           // any edit, rejection, escalation or flagged draft resets to zero
  if (!ok && ks.autonomous) revoke(state, key, "human changed or rejected a draft");
  const cat = key.split(":")[0] ?? "";
  const blocked = NEVER_AUTO.has(cat as never);
  ks.eligible = ks.streak >= STREAK_TARGET && !blocked && !state.killSwitch;
  if (ks.eligible && AUTONOMY_ON && !ks.autonomous) { ks.autonomous = true; ks.revokedReason = null; }
  return ks;
}

/** Per-email guard: even in an autonomous kind, only low-risk, fully-grounded, unflagged drafts may self-send. */
export function canAutoSend(state: State, it: Interaction): boolean {
  if (state.killSwitch) return false;
  const ks = state.kinds[it.topicKey];
  return !!ks?.autonomous && it.classification.risk === "low" && it.kb.status === "answered" && it.violations.length === 0 && !it.forcedHuman && !it.classification.injection_suspected && !NEVER_AUTO.has(it.classification.category);
}

export function revoke(state: State, key: string, reason: string): void {
  const ks = kindState(state, key);
  ks.autonomous = false; ks.eligible = false; ks.streak = 0; ks.revokedReason = reason;
}

/** Quality monitor: reviewers spot-check auto-sent mail. One bad verdict removes autonomy and restarts the 20-count. */
export function recordSpotCheck(state: State, it: Interaction, verdict: "good" | "bad"): void {
  it.spotCheck = verdict;
  if (verdict === "bad") revoke(state, it.topicKey, `bad spot-check on ${it.id}`);
}

/** Help-center article changed => answers grounded in it are stale; every kind on that topic loses autonomy. */
export function revokeTopic(state: State, topic: string): string[] {
  const hit = Object.keys(state.kinds).filter((k) => k.endsWith(`:${topic}`) && state.kinds[k]?.autonomous);
  hit.forEach((k) => revoke(state, k, `knowledge article "${topic}" changed`));
  return hit;
}
