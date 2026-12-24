// What the page of a WARHOST server looks like today: the ONE place with element ids and labels for the lab.
//
// When the page is redesigned, rewrite this file and keep the names of its methods. The flows in
// flows.mjs say what an owner does and must not change with the looks.
// Its counterpart for the page's addresses and JSON is tests/lab/page.py.

const TAB = { name: "rules", money: "rules", time: "rules", score: "rules", income: "rules", upkeep: "rules", players: "rules", team: "rules", minimum: "rules" };

export class ServerPage {
  constructor(page, base) {
    this.page = page;
    this.base = base;
  }

  // Opens the page and waits until it shows a server with its settings, or asks for the password.
  async open() {
    await this.page.goto(this.base + "/");
    await this.page.reload(); // the address of the open tab stays the same, so goto alone would not load anything again
    await this.page.waitForSelector("body:not(.unread) #strip, #gate:not([hidden])");
    if (!await this.asksForPassword()) await this.page.waitForSelector("#wall[data-complete]", { state: "attached" });
  }

  async asksForPassword() { return this.page.locator("#gate").isVisible(); }
  async signIn(password) {
    await this.page.locator("#pw").fill(password);
    await this.page.keyboard.press("Enter");
    await this.page.waitForSelector("body:not(.unread) #strip");
    await this.page.waitForSelector("#wall[data-complete]", { state: "attached" });
  }

  async tab(name) { await this.page.locator("#tab-" + name).click(); }
  text(selector) { return this.page.locator(selector).innerText().then((words) => words.replace(/\s+/g, " ").trim()); }

  // The servers of the machine

  async servers() { return this.page.locator(".tile .t-open").evaluateAll((tiles) => tiles.map((tile) => +tile.id.slice(4))); }
  async openServer(port) {
    await this.page.locator("#srv-" + port).click();
    await this.page.waitForSelector("body:not(.unread) #strip");
  }
  async state(port) { return port ? this.text("#ts-" + port) : this.text("#strip"); }
  async waitForState(pattern, port) {
    const where = port ? "#ts-" + port : "#strip";
    await this.page.waitForFunction(([selector, source]) => new RegExp(source).test(document.querySelector(selector)?.innerText), [where, pattern], { timeout: 60000 }).catch(async () => {
      throw new Error(`the state never was "${pattern}", the page says ${JSON.stringify(await this.state(port))}`);
    });
  }
  // The large Start or Stop of the open server, or the small one on the tile of another.
  async press(port) { await this.page.locator(port ? "#go-" + port : "#go-big").click(); }
  async mainButton() { return this.text("#go-big"); }

  // Messages

  async notices() { return (await this.page.locator(".slip").allInnerTexts()).join("\n"); }
  async memos() { return this.text("#plate-memos"); }
  async waitUntilSaved() { await this.page.locator("#dock").waitFor({ state: "hidden" }); }
  async canSave() {
    const save = this.page.locator("#dock-save");
    return await save.isVisible() && await save.isEnabled();
  }

  // The match rules

  async name() {
    await this.tab("rules");
    return this.page.locator("#r-serverName").inputValue();
  }
  async setName(text) {
    await this.tab("rules");
    await this.page.locator("#r-serverName").fill(text);
  }

  // Every setting of a match, by the lab's neutral name.
  static choices = { time: "timeLimit", score: "scoreLimit", income: "incomeRate", upkeep: "upkeep" };
  static numbers = { players: "players", team: "team", minimum: "minPlayers" };

  async setting(name) {
    await this.tab(TAB[name]);
    if (name === "money") return this.text("output[for=r-initMoney]");
    if (ServerPage.numbers[name]) return this.page.locator("#r-" + ServerPage.numbers[name]).inputValue();
    return this.page.locator(`[name=r-${ServerPage.choices[name]}]:checked`).inputValue();
  }

  async set(name, value) {
    await this.tab(TAB[name]);
    if (name === "money") {
      const ruler = this.page.locator("#r-initMoney");
      await ruler.press("Home");
      for (let step = 0; step < 10 && await this.setting("money") !== String(value); step += 1) await ruler.press("ArrowRight");
    } else if (ServerPage.numbers[name]) {
      const field = this.page.locator("#r-" + ServerPage.numbers[name]);
      await field.fill(String(value));
      await field.press("Tab");
    } else {
      await this.page.locator(`label:has([name=r-${ServerPage.choices[name]}][value="${value}"])`).click();
    }
  }

  // "NATO vs PACT", "NATO vs NATO" or "PACT vs PACT".
  async setOpposition(label) {
    await this.tab("rules");
    await this.page.locator("label:has([name=r-gameType])", { hasText: label }).click();
  }
  async opposition() {
    await this.tab("rules");
    return this.text("label:has([name=r-gameType]:checked)");
  }

  // Maps

  async search(text) {
    await this.tab("maps");
    await this.page.locator("#q").fill(text);
  }
  async filter(size, rule) {
    await this.tab("maps");
    await this.page.locator(`#f-size label:has([value="${size || "all"}"])`).click();
    await this.page.locator(`#f-rule label:has([value="${rule || "all"}"])`).click();
  }

  // Every map on show. `pack` leaves only the maps of that mod.
  async shownMaps() {
    return this.page.locator("#wall li:not([hidden]) [data-id]:not([hidden])").evaluateAll((sheets) => sheets.map((sheet) => {
      const item = sheet.closest("li"), said = item.innerText + " " + (sheet.getAttribute("aria-label") || "");
      return { id: sheet.dataset.id, name: item.querySelector(".m-name").textContent, size: item.querySelector(".m-top b").textContent,
        rule: /pair/.test(item.firstElementChild.className) ? sheet.innerText.trim() : /Destruction/.test(said) ? "Destruction" : "Conquest" };
    }));
  }
  async showMapsOf(mod) {
    await this.tab("mods");
    await this.page.locator(".mod", { hasText: mod }).locator(".by button").click();
  }
  async pickMap(id) { await this.page.locator(`#wall [data-id="${id}"]`).click(); }

  // The scenario ID the page says is chosen.
  async chosenMap() { return this.page.locator("#wall [data-id][aria-pressed=true]").getAttribute("data-id"); }

  // Whether Tab, pressed from the search field on, ever stops on a map.
  async reachesMapsByKeyboard() {
    await this.tab("maps");
    await this.page.locator("#q").focus();
    for (let turn = 0; turn < 15; turn += 1) {
      await this.page.keyboard.press("Tab");
      if (await this.page.evaluate(() => Boolean(document.activeElement.closest("#wall")))) return true;
    }
    return false;
  }

  // Workshop mods

  mod(name) { return this.page.locator(".mod", { hasText: name }).locator(".switch"); }
  async turnOn(name) {
    await this.tab("mods");
    if (!await this.isOn(name)) await this.mod(name).click();
  }
  async isOn(name) {
    await this.tab("mods");
    return this.mod(name).locator("input").isChecked();
  }

  // The last thing of every tab, which must be reachable with the mouse wheel. `chosen` tells whether a click worked.
  lists() {
    const area = this.page.locator("#table"), nothing = () => "";
    const sheet = this.page.locator("#wall li:not([hidden])").last().locator("[data-id]:not([hidden])").last();
    return [
      { name: "the maps", tab: "maps", area, box: this.page.locator("#wall"), last: sheet, key: () => sheet.getAttribute("data-id"), chosen: async (id) => await this.chosenMap() === id },
      { name: "the mods", tab: "mods", area, box: this.page.locator("#view-mods"), last: this.page.locator(".mod:visible").last().locator(".switch"), key: nothing,
        chosen: () => this.page.locator(".mod:visible").last().locator("[role=switch]").isChecked() },
      { name: "the match rules", tab: "rules", area, box: this.page.locator("#rules"), last: this.page.locator("[aria-label='Fewer: Min players']"), key: nothing,
        chosen: async () => await this.page.locator("#r-minPlayers").inputValue() === "1" },
    ];
  }

  // Players against AI

  async showAiSetup() {
    await this.tab("rules");
    await this.page.locator("label:has([name=r-setup][value=pve])").click();
    await this.page.locator("#add-deck").click();
  }

  // Saving

  async save() { await this.page.locator("#dock-save").click(); }
  async saveAndRestart() { await this.page.locator("#dock-go").click(); }
  async undo() {
    if (await this.page.locator("#dock-undo").isVisible()) await this.page.locator("#dock-undo").click();
    await this.pause();
  }
  // After a press in the save bar or on an answer the page takes no other for a moment, so that a double tap does no harm.
  async pause() { await this.page.waitForTimeout(660); }

  // The question before people are sent out, or "" when none is open.
  async question() { return await this.page.locator("#ask").isVisible() ? this.text("#ask") : ""; }
  async confirm() {
    await this.pause();
    await this.page.locator("#ask-now").click();
  }
  async cancel() {
    await this.pause();
    await this.page.locator("#ask-no").click();
  }
}
