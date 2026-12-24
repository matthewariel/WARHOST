// What the page of a WARHOST server looks like today: the ONE place with element ids and labels.
//
// When the page is redesigned, rewrite this file and keep the names of its methods. The flows in
// flows.mjs say what an owner does and must not change with the looks.
// Its counterpart for the page's addresses and JSON is tests/lab/page.py.

export class ServerPage {
  constructor(page, base) {
    this.page = page;
    this.base = base;
  }

  // Opens the page and waits until it shows a lobby or says why it cannot.
  async open() {
    await this.page.goto(this.base + "/");
    await this.page.waitForFunction(() =>
      document.querySelector("#base-rows tr") || document.querySelector("#status").textContent.trim());
  }

  async message() { return (await this.page.locator("#status").textContent()).trim(); }

  // The message after an action, once it is there and matches.
  async waitForMessage(pattern) {
    await this.page.waitForFunction(([source]) =>
      new RegExp(source, "i").test(document.querySelector("#status").textContent), [pattern]).catch(async () => {
      throw new Error(`no message with "${pattern}" came, the page says ${JSON.stringify(await this.message())}`);
    });
    return this.message();
  }

  async canSave() {
    return await this.page.locator("#save").isEnabled() || await this.page.locator("#restart").isEnabled();
  }

  // The form

  async name() { return this.page.locator("#serverName").inputValue(); }
  async setName(text) { await this.page.locator("#serverName").fill(text); }

  // Every setting of a match, by the lab's neutral name.
  static settings = {
    money: "#initMoney", time: "#timeLimit", score: "#scoreLimit", income: "#incomeRate", upkeep: "#upkeep",
    players: "#players", team: "#team", minimum: "#minPlayers",
  };

  async setting(name) { return this.page.locator(ServerPage.settings[name]).inputValue(); }

  async set(name, value) {
    const field = this.page.locator(ServerPage.settings[name]);
    if (await field.evaluate((element) => element.tagName) === "SELECT") await field.selectOption(String(value));
    else await field.fill(String(value));
  }

  // "NATO vs PACT", "NATO vs NATO" or "PACT vs PACT", picked the way an owner does.
  async setOpposition(label) {
    await this.page.locator("#gameType-button").click();
    await this.page.locator("#gameType-menu").getByRole("option", { name: label, exact: true }).click();
  }

  async opposition() { return (await this.page.locator("#gameType-button").textContent()).trim(); }

  // Maps

  async search(text) { await this.page.locator("#filter").fill(text); }
  async filter(size, rule) {
    await this.page.locator("#size").selectOption(size ? { label: size } : "");
    await this.page.locator("#mode").selectOption(rule ? { label: rule } : "");
  }

  // The rows on show in the list of the game's own maps, or of the mod's.
  rows(list = "base") { return this.page.locator(list === "base" ? "#base-rows tr[data-id]" : "#mod-rows tr[data-id]"); }
  async shownMaps(list) {
    return this.rows(list).evaluateAll((rows) => rows.map((row) => ({
      id: row.dataset.id, name: row.cells[0].textContent, size: row.cells[1].textContent, rule: row.cells[2].textContent })));
  }

  async pickMap(id) { await this.page.locator(`tr[data-id="${id}"]`).click(); }

  // The scenario ID the page says is chosen.
  async chosenMap() { return (await this.page.locator("#detail-id").textContent()).replace("Scenario ID: ", "").trim(); }

  // Whether Tab, pressed from the search field on, ever stops on something in the map list.
  async reachesMapsByKeyboard() {
    await this.page.locator("#filter").focus();
    for (let turn = 0; turn < 40; turn += 1) {
      await this.page.keyboard.press("Tab");
      if (await this.page.evaluate(() => Boolean(document.activeElement.closest("#base-rows")))) return true;
    }
    return false;
  }

  // Workshop mods

  mod(name) { return this.page.locator(".workshop label", { hasText: name }).locator("input"); }
  async turnOn(name) { await this.mod(name).check(); }
  async isOn(name) { return this.mod(name).isChecked(); }

  // Lists whose last row must be reachable with the mouse wheel: the pointer rests on `box`, or on `area`
  // while the box is out of sight. `key` names the last entry, `chosen` tells whether a click chose it.
  lists() {
    const maps = this.page.locator("section.maps");
    const lobby = this.page.locator(".layout > section").last();
    const rows = (name, body) => {
      const last = this.page.locator(`${body} tr[data-id]`).last();
      return { name, area: maps, box: this.page.locator(".list", { has: this.page.locator(body) }), last,
        key: () => last.getAttribute("data-id"), chosen: async (id) => await this.chosenMap() === id };
    };
    // A mod moves to the top of its list when it is turned on.
    const mods = (name, box) => {
      const last = this.page.locator(`${box} label`).last();
      return { name, area: maps, box: this.page.locator(box), last, key: () => last.locator(".mod-name").textContent(), chosen: (mod) => this.isOn(mod) };
    };
    return [
      rows("the game's own maps", "#base-rows"),
      rows("the mod's maps", "#mod-rows"),
      { name: "the settings, down to the last button", area: lobby, box: lobby, last: this.page.locator("#restart"),
        key: () => "", chosen: () => this.asks() },
      mods("map packs", "#mod-checks"),
      mods("other mods", "#other-checks"),
    ];
  }

  // Players against AI

  async showAiSetup() {
    await this.page.locator("#setup").selectOption("pve");
    await this.page.locator("#add-deck").click();
  }

  // Saving

  async save() { await this.page.locator("#save").click(); }
  async saveAndRestart() { await this.page.locator("#restart").click(); }

  // The question before a restart, or "" when none is open.
  async question() {
    const box = this.page.locator("#confirm-box");
    return await box.isVisible() ? (await this.page.locator("#confirm-text").textContent()).trim() : "";
  }

  async asks() {
    await this.page.locator("#confirm-box").waitFor({ state: "visible" });
    return true;
  }

  async confirm() { await this.page.locator("#confirm-yes").click(); }
  async cancel() { await this.page.locator("#confirm-no").click(); }
}
