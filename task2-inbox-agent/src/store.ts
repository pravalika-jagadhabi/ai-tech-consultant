import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import type { State } from "./types.js";

const EMPTY = (): State => ({ interactions: [], kinds: {}, rules: [], promptVersion: 1, outbox: [], killSwitch: false });

/** JSON-file store with atomic writes. Chosen for zero setup; swap for SQLite/Postgres behind the same two methods. */
export class Store {
  state: State;
  constructor(private readonly path = process.env.INBOX_STATE ?? "data/state.json") {
    this.state = existsSync(path) ? (JSON.parse(readFileSync(path, "utf8")) as State) : EMPTY();
  }
  save(): void {
    mkdirSync(dirname(this.path), { recursive: true });
    const tmp = this.path + ".tmp";
    writeFileSync(tmp, JSON.stringify(this.state, null, 1));
    renameSync(tmp, this.path);
  }
  reset(): void { this.state = EMPTY(); this.save(); }
}
