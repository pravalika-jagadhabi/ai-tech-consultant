import { z } from "zod";

export const CATEGORIES = ["how_to", "troubleshooting", "project_request", "refund_cancellation", "complaint", "quote_request", "follow_up"] as const;
export type Category = (typeof CATEGORIES)[number];
export const RiskSchema = z.enum(["low", "medium", "high"]);
export type Risk = z.infer<typeof RiskSchema>;

export const ClassificationSchema = z.object({
  category: z.enum(CATEGORIES),
  risk: RiskSchema,
  summary: z.string().min(1),
  urgent: z.boolean(),
  injection_suspected: z.boolean(),
});
export type Classification = z.infer<typeof ClassificationSchema>;

export const DraftSchema = z.object({
  reply: z.string().min(1),
  used_sources: z.array(z.string()),
  next_action: z.string().nullable(),
});
export type DraftOut = z.infer<typeof DraftSchema>;

export interface Email { id: string; from: string; subject: string; body: string; receivedAt: string }

export const KnowledgeResponseSchema = z.object({
  status: z.enum(["answered", "insufficient_evidence", "error"]),
  answer: z.string(),
  sources: z.array(z.object({ title: z.string().nullable(), url: z.string(), section: z.string().nullable().optional() })),
  confidence: z.string(),
  needs_human: z.boolean(),
  escalation_id: z.number().nullable(),
});
export interface KnowledgeResult {
  /** "unavailable" = the Knowledge Brain could not be reached; we never invent facts in that case. */
  status: "answered" | "insufficient_evidence" | "error" | "unavailable";
  answer: string;
  sources: { title: string | null; url: string }[];
  confidence: string;
  escalationId: number | null;
  error?: string;
}

export type InteractionStatus = "pending" | "sent" | "rejected" | "escalated";
export interface Decision { action: "send" | "edit" | "reject" | "escalate"; finalText: string | null; reason: string | null; at: string }
export interface Interaction {
  id: string;
  email: Email;
  classification: Classification;
  classifiedBy: string;
  topicKey: string;
  kb: KnowledgeResult;
  draft: string;
  draftModel: string;
  violations: string[];
  forcedHuman: boolean;
  promptVersion: number;
  status: InteractionStatus;
  decision?: Decision;
  editRatio?: number;
  autoSent?: boolean;
  spotCheck?: "good" | "bad";
}

export interface Rule { id: string; version: number; kind: "avoid_phrase" | "style"; text: string; category: Category | "*"; active: boolean; createdAt: string; evidence: string[]; regression?: { before: number; after: number; ok: boolean } }
export interface CategoryState { streak: number; eligible: boolean; autonomous: boolean; revokedReason: string | null; history: { id: string; unchanged: boolean }[] }
export interface State { interactions: Interaction[]; kinds: Record<string, CategoryState>; rules: Rule[]; promptVersion: number; outbox: { interactionId: string; to: string; text: string; auto: boolean; at: string }[]; killSwitch: boolean }
