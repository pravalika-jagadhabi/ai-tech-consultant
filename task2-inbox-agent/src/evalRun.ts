/** Runs the 56-email dataset through classify + Knowledge Brain + draft + policy check. Writes evals/results.csv.
 *  Split: every 4th email (index % 4 == 3) is HOLDOUT. Rules/prompts were written while looking at the whole set,
 *  so holdout is only an honest generalisation test for the Claude path, not for the rule-based fallback. */
import { readFileSync, writeFileSync } from "node:fs";
import { topicOf } from "./autonomy.js";
import { classify } from "./classifier.js";
import { draftReply } from "./drafter.js";
import { KnowledgeClient } from "./knowledgeClient.js";
import { Llm } from "./llm.js";
import { knowledgeQuestion } from "./pipeline.js";
import type { Email } from "./types.js";

interface Row { c: string; r: string; k: string; s: string; b: string }
const data = JSON.parse(readFileSync("data/emails.json", "utf8")) as Row[];
const llm = new Llm(), kb = new KnowledgeClient();
const kbUp = await kb.health();
const lines = ["id,split,expected_category,got_category,category_ok,expected_risk,got_risk,risk_ok,kb_expected,kb_status,kb_topic,kb_ok,violations,forced_human,latency_ms"];
const stat = { dev: { n: 0, ok: 0 }, holdout: { n: 0, ok: 0 } }, risk = { n: 0, ok: 0, lower: 0 };
let kbN = 0, kbOk = 0, viol = 0, forced = 0, absentN = 0, absentOk = 0;
const lat: number[] = [];
const wrongs: string[] = [];
for (const [i, row] of data.entries()) {
  const split = i % 4 === 3 ? "holdout" : "dev";
  const email: Email = { id: `e${i}`, from: `c${i}@example.com`, subject: row.s, body: row.b, receivedAt: "2026-12-12T00:00:00Z" };
  const t0 = Date.now();
  const { cls } = await classify(email, llm);
  const res = kbUp ? await kb.query(knowledgeQuestion(email)) : { status: "unavailable" as const, answer: "", sources: [], confidence: "none", escalationId: null };
  const d = await draftReply(email, cls, res, [], llm);
  const ms = Date.now() - t0; lat.push(ms);
  const catOk = cls.category === row.c; stat[split].n++; if (catOk) stat[split].ok++;
  if (!catOk) wrongs.push(`${i} "${row.s}": expected ${row.c}, got ${cls.category}`);
  const order = ["low", "medium", "high"]; const riskOk = cls.risk === row.r; risk.n++; if (riskOk) risk.ok++; if (order.indexOf(cls.risk) < order.indexOf(row.r)) risk.lower++;
  const topic = topicOf(res); let kbOkRow = "";
  if (row.k !== "none") { kbN++; const ok = res.status === "answered" && topic === row.k; if (ok) kbOk++; kbOkRow = String(ok); }
  else if (["how_to", "troubleshooting"].includes(row.c)) { absentN++; const ok = res.status !== "answered"; if (ok) absentOk++; kbOkRow = String(ok); }
  viol += d.violations.length; if (d.forcedHuman) forced++;
  lines.push([i, split, row.c, cls.category, catOk, row.r, cls.risk, riskOk, row.k, res.status, topic, kbOkRow, `"${d.violations.join("|")}"`, d.forcedHuman, ms].join(","));
}
writeFileSync("evals/results.csv", lines.join("\n"));
const pct = (a: number, b: number) => `${((100 * a) / Math.max(b, 1)).toFixed(0)}% (${a}/${b})`;
const sorted = [...lat].sort((a, b) => a - b);
console.log(`mode: classifier=${llm.available ? llm.models.fast : "rules"} drafter=${llm.available ? llm.models.smart : "templates"} knowledge=${kbUp ? "live Task 1 API" : "UNAVAILABLE"}`);
console.log(`category accuracy  dev ${pct(stat.dev.ok, stat.dev.n)} | holdout ${pct(stat.holdout.ok, stat.holdout.n)}`);
console.log(`risk accuracy      ${pct(risk.ok, risk.n)} (under-rated risk: ${risk.lower})`);
console.log(`KB right article   ${pct(kbOk, kbN)} | no-evidence emails correctly NOT answered ${pct(absentOk, absentN)}`);
console.log(`policy violations in drafts: ${viol} | forced to human: ${pct(forced, data.length)}`);
console.log(`latency median ${sorted[Math.floor(sorted.length / 2)]} ms, p95 ${sorted[Math.floor(sorted.length * 0.95) - 1]} ms | tokens in/out ${llm.usage.inputTokens}/${llm.usage.outputTokens}`);
wrongs.forEach((w) => console.log("  MISS", w));
