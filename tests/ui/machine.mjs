// Made-up servers for the browser tests: tests/fake_engine.py with its real pages, driven over its standard input.
import { spawn } from "node:child_process";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";

const engine = path.join(import.meta.dirname, "..", "fake_engine.py");
// People open the page over plain http in their home network. There a browser hides some functions from it, the clipboard for one.
// On 127.0.0.1 it hides nothing, so the tests take this machine's own address.
const own = Object.values(os.networkInterfaces()).flat().find(({ family, internal }) => family === "IPv4" && !internal);
export const address = own ? own.address : "127.0.0.1";

// The game port of one of the five servers, from 0, of the container whose page is on `page`. The fake engine counts the same way.
export const gamePort = (page, number) => page - 1000 + number;

// One container: { base, port, id(number), tell(wish), state(number), end() }. The page knows a server by its game port, which is
// id(number). `states` are those of the first servers, and what is left of the five slots is empty. With the layout "one" there is one
// server and no slot. `wish` is one line for the fake engine, see its head.
export async function machine({ port = 21400, states = ["lobby"], players = 2, password = "", step = 0.35, layout = "many" } = {}) {
  const args = ["-B", engine, "--port", port, "--servers", states.length, "--states", states.join(), "--players", players, "--step", step, "--layout", layout, ...(password ? ["--password", password] : [])];
  const isUp = () => fetch(`http://${address}:${port}/api/hello`).then((reply) => reply.ok, () => false);
  if (await isUp()) throw new Error(`something else answers on port ${port}, perhaps another run of these tests`);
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
  const comeUp = async () => {
    while (!await isUp()) {
      if (child.exitCode !== null || child.signalCode) throw new Error("the fake servers ended");
      await new Promise((resolve) => { setTimeout(resolve, 50); });
    }
  };
  await comeUp();
  const one = {
    port,
    id: (number) => gamePort(port, number),
    base: `http://${address}:${port}/`,
    async tell(...wishes) {
      for (const wish of wishes) {
        child.stdin.write(JSON.stringify(wish) + "\n");
        const said = await line();
        if (said !== "done") throw new Error(`the fake engine says ${said} to ${JSON.stringify(wish)}`);
        // Both start the page again, and a browser that comes too early finds nobody.
        if (wish.others || (wish.fresh && !("server" in wish))) await comeUp();
      }
    },
    // The whole state of one server, whatever its page says.
    async state(number) {
      child.stdin.write(JSON.stringify({ server: number, show: true }) + "\n");
      return JSON.parse(await line());
    },
    async end() {
      if (child.exitCode !== null || child.signalCode) return;
      const gone = new Promise((resolve) => { child.on("exit", resolve); });
      kill();
      child.stdin.end(); // Python looks at a signal only between two lines, and this ends its wait for the next one
      await gone;
      process.off("exit", kill);
    },
  };
  return one;
}
