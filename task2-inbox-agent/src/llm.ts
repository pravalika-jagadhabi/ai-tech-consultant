import Anthropic from "@anthropic-ai/sdk";

export interface Usage { calls: number; inputTokens: number; outputTokens: number; ms: number }
export type Role = "fast" | "smart";

/** Claude wrapper with model routing. No API key => `available` is false and callers use their offline path. */
export class Llm {
  private client: Anthropic | null = process.env.ANTHROPIC_API_KEY ? new Anthropic() : null;
  readonly models: Record<Role, string> = {
    fast: process.env.INBOX_MODEL_FAST ?? "claude-haiku-5-5",
    smart: process.env.INBOX_MODEL_SMART ?? "claude-sonnet-5-5",
  };
  readonly usage: Usage = { calls: 0, inputTokens: 0, outputTokens: 0, ms: 0 };
  get available(): boolean { return this.client !== null; }

  async complete(role: Role, system: string, user: string, maxTokens = 700): Promise<string> {
    if (!this.client) throw new Error("no ANTHROPIC_API_KEY");
    const t0 = Date.now();
    const r = await this.client.messages.create({ model: this.models[role], max_tokens: maxTokens, system, messages: [{ role: "user", content: user }] });
    this.usage.calls++; this.usage.inputTokens += r.usage.input_tokens; this.usage.outputTokens += r.usage.output_tokens; this.usage.ms += Date.now() - t0;
    return r.content.map((b) => (b.type === "text" ? b.text : "")).join("");
  }
}

export function extractJson(text: string): unknown {
  const m = text.match(/\{[\s\S]*\}/);
  if (!m) throw new Error("no JSON object in model output");
  return JSON.parse(m[0]);
}
