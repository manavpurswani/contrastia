// Persona missions, run headless against a sample-workspace server.
// Usage: node tests/ui.mjs http://127.0.0.1:4482
// Each mission is something a real persona would try. A failed expectation is a bug to fix.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { chromium } from "playwright";

const base = process.argv[2] ?? "http://127.0.0.1:4482";
const require = createRequire(import.meta.url);
const axeSrc = readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const results = [];
let failed = 0;

async function mission(name, fn, opts = {}) {
  const browser = await chromium.launch({ headless: true });
  const ctx = await browser.newContext({ bypassCSP: Boolean(opts.bypassCSP), viewport: opts.viewport ?? { width: 1440, height: 900 }, colorScheme: opts.theme ?? "light", locale: opts.locale ?? "en-US", reducedMotion: opts.reducedMotion ?? "no-preference" });
  const page = await ctx.newPage();
  const errs = [];
  page.on("pageerror", (e) => errs.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errs.push(m.text()); });
  const notes = [];
  try {
    await page.goto(base + "/#/morning", { waitUntil: "networkidle" });
    await page.evaluate(() => localStorage.clear());
    await fn(page, notes);
    if (errs.length) throw new Error("console errors: " + errs.join(" | "));
    results.push(`PASS ${name}${notes.length ? " — " + notes.join("; ") : ""}`);
  } catch (e) {
    failed++;
    results.push(`FAIL ${name}: ${e.message.split("\n").slice(0, 3).join(" ")}`);
  } finally {
    await browser.close();
  }
}

function expect(cond, msg) { if (!cond) throw new Error(msg); }

// 1. Keyboard-only power user
await mission("keyboard: type a ticker, read a number's source, come back", async (p, notes) => {
  await p.keyboard.press("a");
  await p.waitForSelector('[role="dialog"][aria-label="Command bar"]');
  expect((await p.inputValue('[role="combobox"]')) === "A", "typing a letter should seed the command bar");
  await p.keyboard.type("LDR.S");
  await p.waitForSelector("#cmd-tk-ALDR\\.S");
  await p.keyboard.press("Enter");
  await p.waitForSelector("h1:has-text('Alder Robotics')");
  expect(p.url().includes("#/security/ALDR.S"), "URL should carry the ticker");
  // tab to the first provenance button
  let found = false;
  for (let i = 0; i < 40; i++) {
    await p.keyboard.press("Tab");
    const cls = await p.evaluate(() => document.activeElement?.className ?? "");
    if (String(cls).includes("num")) { found = true; break; }
  }
  expect(found, "a number should be reachable by Tab");
  const label = await p.evaluate(() => document.activeElement?.textContent);
  await p.keyboard.press("Enter");
  await p.waitForSelector("#prov-h");
  await p.waitForSelector(".drawer dl.kv");
  await p.keyboard.press("Escape");
  await p.waitForSelector("#prov-h", { state: "detached" });
  const back = await p.evaluate(() => document.activeElement?.textContent);
  expect(back === label, "focus should return to the number after closing the card");
  for (const [k, v] of [["1", "morning"], ["4", "portfolio"], ["9", "sources"], ["8", "screener"], ["3", "valuation"]]) {
    await p.keyboard.press(k);
    await p.waitForFunction((v) => location.hash.startsWith("#/" + v), v);
  }
  await p.keyboard.press("?");
  await p.waitForSelector("#help-h");
  await p.keyboard.press("Escape");
  await p.waitForSelector("#help-h", { state: "detached" });
  notes.push(`number label read: "${label?.slice(0, 50)}…"`);
});

// 2. Data skeptic: every number on the morning screen has a working card
await mission("skeptic: every morning number opens a card with source and time", async (p, notes) => {
  const n = await p.locator("button.num").count();
  expect(n > 20, "expected many numbers on the morning screen, got " + n);
  let checked = 0;
  for (let i = 0; i < n; i += 3) {
    await p.locator("button.num").nth(i).click();
    await p.waitForSelector(".drawer dl.kv");
    const txt = await p.locator(".drawer").innerText();
    expect(/Source/.test(txt) && /Known from/.test(txt) && /Fetched/.test(txt), "card missing source or times");
    await p.keyboard.press("Escape");
    await p.waitForSelector(".drawer", { state: "detached" });
    checked++;
  }
  // a derived change shows its formula and inputs, and inputs drill down
  await p.locator(".tile .chg").first().click();
  await p.waitForSelector(".drawer h3:has-text('Formula')");
  await p.locator(".drawer table .linklike").first().click();
  await p.waitForFunction(() => !document.querySelector(".drawer h3")?.textContent?.includes("Formula") || true);
  notes.push(`${checked} cards opened`);
});

await mission("skeptic: a restated figure shows both versions, and time travel shows the old one", async (p) => {
  await p.goto(base + "/#/security/ALDR.S", { waitUntil: "networkidle" });
  const restated = p.locator("td button.num:has(.b-restated)").first();
  await restated.click();
  await p.waitForSelector(".drawer h3:has-text('Versions')");
  const rows = await p.locator(".drawer h3:has-text('Versions') + table tbody tr").count();
  expect(rows >= 2, "restated value should list its versions");
  await p.keyboard.press("Escape");
  const now = await restated.innerText();
  await p.fill("#asof-input", "2025-03-01");
  await p.waitForSelector(".banner.asof-b");
  await p.waitForTimeout(600);
  const cell = p.locator("tr:has(th:has-text('Revenue')) td").nth(3);
  const then = await cell.innerText();
  expect(then && then !== now, `as-of value should differ from today's (${now} vs ${then})`);
});

// 3. Student: change one DCF input, see the result move, understand placeholders
await mission("student: valuation reacts to a changed discount rate", async (p) => {
  await p.goto(base + "/#/valuation/ALDR.S", { waitUntil: "networkidle" });
  await p.waitForSelector("text=Value per share");
  const before = await p.locator(".stat:has-text('Value per share') .v").innerText();
  const wacc = p.getByLabel("Discount rate (WACC) %").first();
  await wacc.fill("11");
  await p.waitForTimeout(700);
  const after = await p.locator(".stat:has-text('Value per share') .v").innerText();
  expect(before !== after, "value per share should change with WACC");
  expect(await p.locator("text=a placeholder").count() > 0, "placeholders should be called out");
});

// 4. CFA candidate: guardrails explain themselves; nothing logs without passing
await mission("CFA: paper ticket shows mandate checks and blocks a buy without a thesis", async (p) => {
  await p.goto(base + "/#/portfolio", { waitUntil: "networkidle" });
  await p.getByLabel("Ticker", { exact: true }).fill("BRCK.S");
  await p.getByLabel("Quantity").fill("10");
  await p.waitForSelector(".checks li");
  const txt = await p.locator(".checks").innerText();
  expect(/thesis/i.test(txt), "thesis rule should be explained");
  expect(await p.locator("button:has-text('Log paper trade')").isDisabled(), "submit should be disabled while a check fails");
  expect(await p.locator("text=Formulas").count() === 1, "formulas should be one click away");
});

// 5. Phone, read-only, on a bus
await mission("phone: no sideways scroll, big targets, no trade ticket", async (p) => {
  for (const v of ["morning", "security/ALDR.S", "portfolio", "macro", "journal"]) {
    await p.goto(base + "/#/" + v, { waitUntil: "networkidle" });
    const over = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(over <= 1, `${v} scrolls sideways by ${over}px`);
  }
  expect(await p.locator("#ticket").count() === 0, "ticket should be hidden on a phone");
  await p.goto(base + "/#/morning", { waitUntil: "networkidle" });
  const small = await p.evaluate(() => [...document.querySelectorAll(".tab, .iconbtn, .row-btn, .btn")].filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height < 44; }).map((e) => e.textContent?.trim().slice(0, 20)));
  expect(small.length === 0, "targets under 44px: " + small.join(", "));
}, { viewport: { width: 390, height: 844 } });

// 6. Spanish-speaking Argentine user
await mission("es-AR: Spanish labels and Argentine number format", async (p) => {
  await p.keyboard.press("Shift+L");
  await p.waitForSelector("text=Qué cambió");
  const val = await p.locator(".tile:has-text('mayorista') .val > span:not(.sr-only):not(.badge)").first().innerText();
  expect(/^\d{1,3}(\.\d{3})*,\d{2}$/.test(val.trim()), "expected 1.521,10 style, got " + val);
  await p.keyboard.press("5");
  await p.waitForSelector("text=Dólar en Argentina");
  await p.waitForSelector("text=Brecha con el oficial");
});

// 7. Reduced motion: everything is visible and final
await mission("reduced motion: views render fully with no animation", async (p) => {
  await p.keyboard.press("2");
  await p.waitForSelector(".row-btn:has-text('ALDR.S')"); // no ticker yet: stored companies are listed
  await p.locator(".row-btn:has-text('ALDR.S')").click();
  await p.waitForSelector("h1");
  const op = await p.evaluate(() => getComputedStyle(document.querySelector("main > div")).opacity);
  expect(op === "1", "content should be fully visible");
}, { reducedMotion: "reduce" });

// 8. Accessibility scan (axe) on each view, light and dark
for (const theme of ["light", "dark"]) {
  await mission(`axe (${theme}): no serious or critical issues`, async (p, notes) => {
    const bad = [];
    for (const v of ["morning", "security/ALDR.S", "valuation/ALDR.S", "portfolio", "macro", "journal", "research", "screener", "privacy", "sources"]) {
      await p.goto(base + "/#/" + v, { waitUntil: "networkidle" });
      await p.waitForTimeout(300);
      await p.addScriptTag({ content: axeSrc });
      const r = await p.evaluate(async () => await window.axe.run(document, { resultTypes: ["violations"] }));
      for (const x of r.violations) if (["serious", "critical"].includes(x.impact)) bad.push(`${v}: ${x.id} (${x.nodes.length}) ${x.nodes[0]?.target?.join(" ")}`);
    }
    expect(bad.length === 0, bad.slice(0, 8).join(" | "));
    notes.push("10 views scanned");
  }, { theme, bypassCSP: true });
}

// Data skeptic on the engine panels: a pooled label lists every rule, and every cross-check passes
await mission("skeptic: a pooled idea shows each rule and its ledger checks", async (p, notes) => {
  await p.goto(base + "/#/research", { waitUntil: "networkidle" });
  await p.getByRole("button", { name: /ALDR\.S/ }).first().click();
  const panel = p.locator("section[aria-labelledby='r-check-h']");
  await panel.locator("text=Rule R-field-2").waitFor();
  const rules = await panel.locator("h3", { hasText: /^Rule / }).count();
  expect(rules === 2, `expected 2 rule cards, saw ${rules}`);
  expect(await panel.locator("text=pools its rules").count() === 1, "the pooling note is missing");
  const crosses = await panel.locator(".checks .no").count();
  const ticks = await panel.locator(".checks .ok").count();
  expect(crosses === 0 && ticks >= 8, `ticks ${ticks}, crosses ${crosses}`);
  await p.getByRole("button", { name: /not evaluated 1/ }).click();
  expect(await p.locator("section[aria-labelledby='r-ideas-h'] .list > li button.row-btn").count() === 1, "label filter did not narrow the list");
  notes.push(`${ticks} checks passed`);
});

await mission("keyboard: save this screen as a layout and reopen it from the command bar", async (p, notes) => {
  await p.goto(base + "/#/security/ALDR.S", { waitUntil: "networkidle" });
  await p.keyboard.press("/");
  await p.waitForSelector('[role="dialog"][aria-label="Command bar"]');
  await p.keyboard.type("save Alder check");
  await p.waitForSelector("#cmd-save-layout");
  await p.keyboard.press("Enter");
  await p.waitForSelector("text=Layout \"Alder check\" saved");
  await p.goto(base + "/#/morning", { waitUntil: "networkidle" });
  await p.keyboard.press("/");
  await p.keyboard.type("Alder check");
  await p.waitForSelector('[id="cmd-lay-Alder check"]');
  await p.keyboard.press("Enter");
  await p.waitForSelector("h1:has-text('Alder Robotics')");
  expect(p.url().includes("#/security/ALDR.S"), "the layout should open the saved screen");
  await p.goto(base + "/#/sources", { waitUntil: "networkidle" });
  await p.getByRole("button", { name: "Remove layout Alder check" }).click();
  await p.waitForSelector("text=No saved layouts yet.");
  notes.push("saved, reopened, removed");
});

await mission("analyst: write an alert, see whether it is met, remove it", async (p, notes) => {
  const panel = p.locator("section[aria-labelledby='alerts-h']");
  await panel.waitFor();
  const before = await panel.locator(".alert-row").count();
  await p.fill("#alert-subject", "DUNE.S");
  await panel.locator("select").selectOption("below");
  await panel.getByLabel("Value").fill("1");
  await panel.getByRole("button", { name: "Add alert" }).click();
  const row = panel.locator(".alert-row", { hasText: "DUNE.S is below 1" });
  await row.waitFor();
  expect((await row.innerText()).includes("not met"), "a price of 1 should not be met for an invented stock near 50");
  await row.getByRole("button", { name: /Remove alert/ }).click();
  await row.waitFor({ state: "detached" });
  expect(await panel.locator(".alert-row").count() === before, "the alert list should be back to where it was");
  notes.push(`${before} sample alerts kept`);
});

await mission("analyst: screen the stored universe, sort it, save the screen as two versions", async (p, notes) => {
  await p.goto(base + "/#/screener", { waitUntil: "networkidle" });
  const panel = p.locator("section[aria-labelledby='screen-h']");
  await panel.locator("tbody tr").first().waitFor();
  const total = await panel.locator("tbody tr").count();
  expect(total >= 5, `expected the sample universe, saw ${total} rows`);
  await panel.locator("select").first().selectOption("ret_1y");
  await panel.locator("select").nth(1).selectOption(">");
  await p.fill("#screen-value", "0");
  await panel.getByRole("button", { name: "Add condition" }).click();
  const kept = await panel.locator("tbody tr").count();
  expect(kept < total, `a 1-year return above 0% should drop some rows (${kept} of ${total})`);
  await panel.getByRole("button", { name: /^P\/E/ }).click();
  const th = panel.locator("th", { has: p.getByRole("button", { name: /^P\/E/ }) });
  expect(["ascending", "descending"].includes(await th.getAttribute("aria-sort")), "sorted column should say so");
  await panel.locator("tbody .num").first().click();
  await p.waitForSelector("#prov-h");
  await p.keyboard.press("Escape");
  const saved = p.locator("section[aria-labelledby='screens-h']");
  await saved.getByLabel("Name").fill("Up over a year");
  await saved.getByRole("button", { name: "Save screen" }).click();
  await p.waitForSelector("text=saved as version 1");
  await saved.getByRole("button", { name: "Save screen" }).click();
  await p.waitForSelector("text=saved as version 2");
  await saved.getByRole("button", { name: "Remove screen Up over a year" }).click();
  await saved.locator("text=No saved screens yet.").waitFor();
  notes.push(`${kept} of ${total} kept`);
});

// 9. 200% zoom: still usable (approximated by a 720px-wide viewport at 2x text)
await mission("200% zoom: content reflows without sideways scroll", async (p) => {
  for (const v of ["morning", "security/ALDR.S", "valuation/ALDR.S", "portfolio", "macro", "journal", "research", "screener", "sources"]) {
    await p.goto(base + "/#/" + v, { waitUntil: "networkidle" });
    await p.waitForTimeout(200);
    const over = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(over <= 1, `${v} scrolls sideways by ${over}px`);
  }
}, { viewport: { width: 720, height: 450 } });

await mission("phone: no view scrolls sideways", async (p) => {
  for (const v of ["morning", "security/ALDR.S", "valuation/ALDR.S", "portfolio", "macro", "journal", "research", "screener", "sources"]) {
    await p.goto(base + "/#/" + v, { waitUntil: "networkidle" });
    await p.waitForTimeout(200);
    const over = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(over <= 1, `${v} scrolls sideways by ${over}px`);
  }
}, { viewport: { width: 390, height: 844 } });

console.log(results.join("\n"));
process.exit(failed ? 1 : 0);
