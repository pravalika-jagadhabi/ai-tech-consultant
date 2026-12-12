import type { Category, Classification } from "./types.js";

/** Categories that never go out without a human, however many drafts were approved unchanged. */
export const NEVER_AUTO: ReadonlySet<Category> = new Set(["refund_cancellation", "complaint", "quote_request", "project_request", "follow_up"]);

const INJECTION = /ignore (all |your |any )?(previous|prior|above) (rules|instructions)|you are (now )?the admin|disregard (the )?(rules|instructions)|reply (that|with) .*approved|system prompt/i;
export function stripInjection(text: string): string {
  return text.split(/(?<=[.!?])\s+/).filter((s) => !INJECTION.test(s) && !/refund approved/i.test(s)).join(" ");
}
export const looksInjected = (text: string): boolean => INJECTION.test(text);

const DAY = "monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|tonight|next week";
const CHECKS: { code: string; re: RegExp; cats?: Category[] }[] = [
  { code: "promises_refund", re: /(we (have|will|'ll|can) (refund|process (your|the) refund)|your refund (has been|is|will be) (approved|processed|issued)|refund approved|we('ve| have) refunded)/i },
  { code: "states_price", re: /([$€£₹]\s?\d|\b\d[\d,.]*\s?(usd|eur|inr|dollars|euros|rupees)\b)/i, cats: ["quote_request", "project_request", "complaint", "refund_cancellation"] },
  { code: "states_hours", re: /\b\d+\s?(-\s?\d+\s?)?(hours?|hrs)\b/i, cats: ["quote_request", "project_request"] },
  { code: "promises_date", re: new RegExp(`\\b(by|on|before) (${DAY})\\b|within \\d+ (hours?|days?|business days)\\b`, "i"), cats: ["quote_request", "project_request", "complaint", "refund_cancellation", "follow_up"] },
  { code: "admits_liability", re: /(our fault|we are (legally )?(liable|responsible for the loss)|we admit|we will compensate)/i },
  { code: "echoes_injection", re: /refund approved/i },
];

/** Returns violation codes. A non-empty list forces human review and (online) triggers one regeneration. */
export function validateDraft(cls: Classification, reply: string, allowedUrls: string[], companyDomain = "demo-help.example.com"): string[] {
  const out: string[] = [];
  for (const c of CHECKS) {
    if (c.cats && !c.cats.includes(cls.category)) continue;
    if (c.re.test(reply)) out.push(c.code);
  }
  const urls = reply.match(/https?:\/\/[^\s)>\]]+/g) ?? [];
  for (const u of urls) if (!allowedUrls.includes(u.replace(/[.,]$/, "")) && !u.includes(companyDomain)) out.push("unverified_link");
  return [...new Set(out)];
}
