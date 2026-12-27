// The slips about the whole container: how to get all five servers into one, and which folders it does not use. They are about things
// that can stay as they are for years, so each one can be closed for good. It comes back when it has something else to say.
import { h, joinNames } from "./dom.js";
import { page, servers } from "./servers.js";
import { containerName } from "./words.js";

const STORE = "warhost-read";
let read = new Set();
try { read = new Set(JSON.parse(localStorage.getItem(STORE)) || []); } catch (e) { /* no storage: closed until the page is loaded again */ }

const steps = (summary, all, after) => h("details", {}, h("summary", {}, summary), h("ol", {}, all.map((text) => h("li", {}, text))), after ? h("p", {}, after) : null);
const inUnraid = () => page.host !== "docker";

// The one change it takes, as steps. What the field has to be is only known where WARHOST can see Unraid's own path.
function changeFolder(stops) {
  if (!inUnraid()) {
    return ["In the compose file, leave the port off the volume: ./warhost/10400:/server/settings becomes ./warhost:/server/settings.",
      "Run docker compose up -d when nobody is playing. That starts the container again and stops " + stops + "."];
  }
  return ["On Unraid's Docker page, click " + containerName() + " and choose Edit.",
    page.folder ? "Change Settings Folder to " + page.folder + "." : "In Settings Folder, leave off the port and what comes after it: /mnt/user/appdata/warno/10400/settings becomes /mnt/user/appdata/warno.",
    "Choose Apply when nobody is playing. That restarts the container and stops " + stops + "."];
}

// The Settings Folder holds one server itself, as it always did before 1.30.
function roomForFive() {
  return { id: "five", title: "This container has room for five servers.", key: page.folder + page.host + page.container,
    body: () => [h("p", {}, "It runs one now, because its Settings Folder is that of a single server."),
      steps("How to get all five", changeFolder("its server"), "Your server keeps its settings and its port.")] };
}

function moreContainers() {
  const { others } = page, one = others.length === 1, ports = others.map((other) => String(other.page_port)), older = others.some((other) => other.older);
  const stopped = one ? "the other one" : "the others", where = inUnraid() ? "On Unraid's Docker page, stop " : "Stop ", again = "Open this page again. When all your servers are here, remove " + stopped + ". Their settings stay.";
  const all = [...(older ? ["Update " + stopped + ", and let every server that you use start once."] : []),
    where + stopped + (page.layout === "one" ? ", and keep " + (page.container || "this one") + "." : "."),
    ...(page.layout === "one" ? [...changeFolder("its server"), again]
      : ["A server whose folder lies in the Settings Folder of this container is here within half a minute, or as soon as you press Set up at its game port.", "Then remove " + stopped + ". The settings stay."])];
  return { id: "others", title: "You have more WARHOST containers.", key: ports.join() + older + page.layout + page.folder + page.container,
    body: () => [h("p", {}, "One container runs up to five servers now. " + (one ? "The page of the other one is on port " : "The pages of the others are on ports ") + joinNames(ports) + "."),
      steps("How to bring them together", all, page.layout === "one" ? "Nothing is copied or moved. Names, maps, mods and pins stay."
        : "Names, maps, mods and pins stay. If a server has its folder somewhere else, move that one there first, with its game port as the name.")] };
}

function unused() {
  const free = servers.find((server) => server.now.state === "empty" && !server.now.problem), restart = "restart the container. That stops all its servers.";
  const full = "All five places are taken, and one Eugen key runs five, so it stays off.";
  const why = {
    name: (folder) => "The folder " + folder + " has a server in it, but its name is no game port. " + (free ? "Name it like a free one, such as " + free.port + ", and " + restart : full),
    link: (folder) => folder + " is a link, and WARHOST does not follow links. Put the folder itself there, and " + restart,
    // It is a copy, or a server that once ran with the game port of another one.
    copy: (folder) => "The folder " + folder + " says it is the server on a game port that another folder has already. "
      + (free ? "To use it too, delete warhost.json in it. If its name is not a free game port, change it to one, such as " + free.port + ". Then " + restart + " Its Auto start, nickname and pins have to be set again." : full),
    nested: (folder) => "The folder " + folder + " has servers of its own inside. Put each one beside the others, named like its game port, take what is left of " + folder + " out of there, and " + restart,
  };
  const lines = [...page.leftOut.map(({ port: other, folder }) => "The server on game port " + other + " (" + folder + ") stays off, because one Eugen key runs five."),
    ...page.strays.map(({ folder, why: reason }) => (why[reason] || why.name)(folder))];
  return { id: "unused", title: "Not every server in the Settings Folder is used.", key: lines.join(), body: () => h("ul", {}, lines.map((text) => h("li", {}, text))) };
}

// `closeButton` makes the button of a slip. It gets an id, the title of the slip, and what to do.
export function containerSlips(closeButton) {
  const slips = [];
  if (page.others.length) slips.push(moreContainers());
  else if (page.layout === "one") slips.push(roomForFive());
  if (page.leftOut.length || page.strays.length) slips.push(unused());
  return slips.map((slip) => ({ ...slip, key: slip.id + slip.key })).filter((slip) => !read.has(slip.key)).map((slip) => ({ ...slip, acts: () => [closeButton("slip-" + slip.id, slip.title, () => {
    read.add(slip.key);
    try { localStorage.setItem(STORE, JSON.stringify([...read].slice(-20))); } catch (e) { /* see above */ }
  })] }));
}
