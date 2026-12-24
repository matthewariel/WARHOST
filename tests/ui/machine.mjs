// Made-up servers for the browser tests: tests/fake_engine.py with its real pages, driven over its standard input.
import { spawn } from "node:child_process";
import path from "node:path";
import readline from "node:readline";

const engine = path.join(import.meta.dirname, "..", "fake_engine.py");

const running = new Set();
export const endAll = () => Promise.all([...running].map((one) => one.end()));

// { base, port, tell(wish), end() }. `wish` is one line for the fake engine, see its head.
export async function machine({ port = 21400, states = ["lobby"], players = 2, password = "", step = 0.35 } = {}) {
  const args = ["-B", engine, "--port", port, "--servers", states.length, "--states", states.join(), "--players", players, "--step", step, ...(password ? ["--password", password] : [])];
  const child = spawn("python3", args.map(String), { stdio: ["pipe", "pipe", "inherit"] });
  const kill = () => child.kill();
  process.on("exit", kill); // also when a check stops on an error
  const lines = readline.createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  const line = async () => {
    const { value, done } = await lines.next();
    if (done) throw new Error("the fake servers ended");
    return value;
  };
  for (let i = 0; i < states.length; i += 1) await line();
  const isUp = () => fetch(`http://127.0.0.1:${port}/api/hello`).then((reply) => reply.ok, () => false);
  while (!await isUp()) await new Promise((resolve) => { setTimeout(resolve, 100); });
  const one = {
    port,
    base: `http://127.0.0.1:${port}/`,
    async tell(...wishes) {
      for (const wish of wishes) {
        child.stdin.write(JSON.stringify(wish) + "\n");
        const said = await line();
        if (said !== "done") throw new Error(`the fake engine says ${said} to ${JSON.stringify(wish)}`);
      }
    },
    async end() {
      const gone = new Promise((resolve) => { child.on("exit", resolve); });
      kill();
      await gone;
      process.off("exit", kill);
      running.delete(one);
    },
  };
  running.add(one);
  return one;
}
