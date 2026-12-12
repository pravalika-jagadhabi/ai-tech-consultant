import { randomUUID } from "node:crypto";
import { KnowledgeResponseSchema, type KnowledgeResult } from "./types.js";

/** Typed client for Task 1's HTTP API. This is the ONLY way Task 2 touches product knowledge. */
export class KnowledgeClient {
  constructor(
    private readonly baseUrl = process.env.KB_URL ?? "http://localhost:8001",
    private readonly apiKey = process.env.KB_API_KEY ?? "",
    private readonly timeoutMs = 8000,
    private readonly retries = 2,
  ) {}

  async health(): Promise<boolean> {
    try {
      const r = await fetch(`${this.baseUrl}/health`, { signal: AbortSignal.timeout(2000) });
      return r.ok;
    } catch { return false; }
  }

  async query(question: string): Promise<KnowledgeResult> {
    let lastErr = "unknown";
    for (let attempt = 0; attempt <= this.retries; attempt++) {
      try {
        const r = await fetch(`${this.baseUrl}/query`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-request-id": randomUUID().slice(0, 12), ...(this.apiKey ? { "x-api-key": this.apiKey } : {}) },
          body: JSON.stringify({ question: question.slice(0, 1900), requester: "inbox-agent", escalate: true }),
          signal: AbortSignal.timeout(this.timeoutMs),
        });
        if (r.status >= 400 && r.status < 500) { lastErr = `HTTP ${r.status}`; break; } // permanent: do not retry
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const j = KnowledgeResponseSchema.parse(await r.json());
        return { status: j.status, answer: j.answer, sources: j.sources.map((s) => ({ title: s.title, url: s.url })), confidence: j.confidence, escalationId: j.escalation_id };
      } catch (e) {
        lastErr = e instanceof Error ? e.message : String(e);
        await new Promise((res) => setTimeout(res, 200 * 2 ** attempt));
      }
    }
    return { status: "unavailable", answer: "", sources: [], confidence: "none", escalationId: null, error: lastErr };
  }
}
