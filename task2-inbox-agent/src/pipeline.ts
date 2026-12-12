import { randomUUID } from "node:crypto";
import { canAutoSend, kindKey, recordHumanOutcome, recordSpotCheck, topicOf } from "./autonomy.js";
import { classify } from "./classifier.js";
import { draftReply } from "./drafter.js";
import { KnowledgeClient } from "./knowledgeClient.js";
import type { Llm } from "./llm.js";
import { stripInjection } from "./policy.js";

/** Task 1 answers focused questions best. Send the subject plus the sentences that actually ask something. */
export function knowledgeQuestion(e: Email): string {
  const body = stripInjection(e.body);
  const qs = body.split(/(?<=[.!?])\s+/).filter((s) => s.includes("?") || /^(is there|i want|i need|please|can you|we need)/i.test(s.trim()));
  const asked = qs.length ? qs.join(" ") : body.split(/(?<=[.!?])\s+/).slice(0, 1).join(" ");
  return `${e.subject}. ${asked}`.slice(0, 600);
}
import { editRatio } from "./similarity.js";
import type { Store } from "./store.js";
import type { Email, Interaction, KnowledgeResult } from "./types.js";

const NEEDS_FACTS = new Set(["how_to", "troubleshooting", "project_request", "quote_request", "refund_cancellation"]);

export class Agent {
  constructor(readonly store: Store, readonly kb: KnowledgeClient, readonly llm: Llm) {}

  async process(email: Email): Promise<Interaction> {
    const { cls, by } = await classify(email, this.llm);
    let kb: KnowledgeResult = { status: "insufficient_evidence", answer: "", sources: [], confidence: "none", escalationId: null, error: "not queried for this category" };
    if (NEEDS_FACTS.has(cls.category)) kb = await this.kb.query(knowledgeQuestion(email));
    const d = await draftReply(email, cls, kb, this.store.state.rules, this.llm);
    const it: Interaction = {
      id: randomUUID().slice(0, 8), email, classification: cls, classifiedBy: by, topicKey: kindKey(cls.category, topicOf(kb)),
      kb, draft: d.reply, draftModel: d.model, violations: d.violations, forcedHuman: d.forcedHuman, promptVersion: this.store.state.promptVersion, status: "pending",
    };
    if (canAutoSend(this.store.state, it)) {
      it.status = "sent"; it.autoSent = true; it.editRatio = 0;
      it.decision = { action: "send", finalText: it.draft, reason: "autonomous", at: new Date().toISOString() };
      this.store.state.outbox.push({ interactionId: it.id, to: email.from, text: it.draft, auto: true, at: it.decision.at });
    }
    this.store.state.interactions.push(it);
    this.store.save();
    return it;
  }

  decide(id: string, action: "send" | "edit" | "reject" | "escalate", finalText?: string, reason?: string): Interaction {
    const it = this.store.state.interactions.find((i) => i.id === id);
    if (!it) throw new Error("unknown interaction");
    if (it.status !== "pending") throw new Error(`already ${it.status}`); // blocks double sends on retries
    const at = new Date().toISOString();
    if (action === "send") { it.status = "sent"; it.editRatio = 0; it.decision = { action, finalText: it.draft, reason: reason ?? null, at }; }
    else if (action === "edit") {
      if (!finalText?.trim()) throw new Error("edit needs finalText");
      it.status = "sent"; it.editRatio = editRatio(it.draft, finalText); it.decision = { action, finalText, reason: reason ?? null, at };
    } else if (action === "reject") {
      it.status = "rejected"; it.editRatio = 1; it.decision = { action, finalText: finalText ?? null, reason: reason ?? null, at };
    } else { it.status = "escalated"; it.decision = { action, finalText: null, reason: reason ?? null, at }; }
    const text = it.decision.finalText;
    if (text && (it.status === "sent" || (it.status === "rejected" && finalText))) this.store.state.outbox.push({ interactionId: it.id, to: it.email.from, text, auto: false, at });
    recordHumanOutcome(this.store.state, it);
    this.store.save();
    return it;
  }

  spotCheck(id: string, verdict: "good" | "bad"): Interaction {
    const it = this.store.state.interactions.find((i) => i.id === id && i.autoSent);
    if (!it) throw new Error("not an auto-sent interaction");
    recordSpotCheck(this.store.state, it, verdict);
    this.store.save();
    return it;
  }
}
