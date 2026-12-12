import express from "express";
import { readFileSync } from "node:fs";
import { z } from "zod";
import { revokeTopic, STREAK_TARGET } from "./autonomy.js";
import { KnowledgeClient } from "./knowledgeClient.js";
import { gateAndActivate, proposeRules, rollbackLastRule } from "./learning.js";
import { Llm } from "./llm.js";
import { Agent } from "./pipeline.js";
import { Store } from "./store.js";

const store = new Store(), kb = new KnowledgeClient(), llm = new Llm();
const agent = new Agent(store, kb, llm);
const app = express();
app.use(express.json({ limit: "200kb" }));
app.use(express.static("public"));

const EmailIn = z.object({ from: z.string().email().default("customer@example.com"), subject: z.string().min(1).max(300), body: z.string().min(1).max(20000) });
const wrap = (fn: express.RequestHandler): express.RequestHandler => async (req, res, next) => { try { await fn(req, res, next); } catch (e) { res.status(400).json({ error: e instanceof Error ? e.message : String(e) }); } };

app.get("/api/health", wrap(async (_q, res) => { res.json({ knowledgeBrain: await kb.health(), llm: llm.available ? `claude (${llm.models.fast} / ${llm.models.smart})` : "offline (rules + templates)", streakTarget: STREAK_TARGET }); }));
app.get("/api/inbox", (_q, res) => res.json([...store.state.interactions].reverse().slice(0, 100)));
app.post("/api/emails", wrap(async (req, res) => {
  const e = EmailIn.parse(req.body);
  res.status(201).json(await agent.process({ id: crypto.randomUUID().slice(0, 8), receivedAt: new Date().toISOString(), ...e }));
}));
app.post("/api/samples/:n", wrap(async (req, res) => {
  const all = JSON.parse(readFileSync("data/emails.json", "utf8")) as { s: string; b: string }[];
  const n = Math.min(Number(req.params.n) || 3, all.length), out = [];
  for (const [i, x] of all.slice(0, n).entries()) out.push(await agent.process({ id: `s${i}`, from: `customer${i}@example.com`, subject: x.s, body: x.b, receivedAt: new Date().toISOString() }));
  res.status(201).json(out.length);
}));
const Decision = z.object({ action: z.enum(["send", "edit", "reject", "escalate"]), finalText: z.string().optional(), reason: z.string().optional() });
app.post("/api/interactions/:id/decision", wrap((req, res) => { const d = Decision.parse(req.body); res.json(agent.decide(String(req.params.id), d.action, d.finalText, d.reason)); }));
app.post("/api/interactions/:id/spotcheck", wrap((req, res) => res.json(agent.spotCheck(String(req.params.id), z.enum(["good", "bad"]).parse(req.body.verdict)))));
app.get("/api/stats", (_q, res) => {
  const s = store.state, done = s.interactions.filter((i) => i.status === "sent" && !i.autoSent);
  res.json({ total: s.interactions.length, pending: s.interactions.filter((i) => i.status === "pending").length, autoSent: s.interactions.filter((i) => i.autoSent).length,
    humanEditRate: done.length ? done.filter((i) => (i.editRatio ?? 0) > 0).length / done.length : null, kinds: s.kinds, rules: s.rules, promptVersion: s.promptVersion, killSwitch: s.killSwitch, llmUsage: llm.usage });
});
app.post("/api/learn", wrap(async (_q, res) => {
  const cases = store.state.interactions.filter((i) => i.status !== "pending").map((i) => ({ email: i.email, cls: i.classification, kb: i.kb }));
  const results = [];
  for (const c of proposeRules(store.state)) results.push(await gateAndActivate(store.state, c, cases, llm));
  store.save(); res.json(results);
}));
app.post("/api/rules/rollback", wrap((_q, res) => { const r = rollbackLastRule(store.state); store.save(); res.json(r); }));
app.post("/api/killswitch", wrap((req, res) => { store.state.killSwitch = !!req.body.on; if (store.state.killSwitch) Object.values(store.state.kinds).forEach((k) => { k.autonomous = false; }); store.save(); res.json({ killSwitch: store.state.killSwitch }); }));
app.post("/api/knowledge-changed", wrap((req, res) => { const r = revokeTopic(store.state, z.string().parse(req.body.topic)); store.save(); res.json({ revoked: r }); }));

const port = Number(process.env.PORT ?? 3000);
app.listen(port, () => console.log(`Inbox Agent on http://localhost:${port}`));
