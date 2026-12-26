// Headless screenshots of every view, desktop and phone, light and dark.
// Usage: node tests/shots.mjs http://127.0.0.1:4482 <outdir>
import { chromium } from "playwright";
const base = process.argv[2] ?? "http://127.0.0.1:4482";
const out = process.argv[3] ?? "shots";
const views = ["morning", "security/ALDR.S", "valuation/ALDR.S", "portfolio", "macro", "journal", "research", "sources", "privacy"];
const sizes = { desk: { width: 1440, height: 900 }, phone: { width: 390, height: 844 } };
const browser = await chromium.launch({ headless: true });
const errors = [];
for (const [sz, vp] of Object.entries(sizes)) {
  for (const theme of ["light", "dark"]) {
    const ctx = await browser.newContext({ viewport: vp, colorScheme: theme, deviceScaleFactor: 1, locale: "en-US" });
    const page = await ctx.newPage();
    page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") errors.push(`${sz}/${theme}: ${m.text()}`); });
    page.on("pageerror", (e) => errors.push(`${sz}/${theme} pageerror: ${e.message}`));
    for (const v of views) {
      if (theme === "dark" && sz === "phone" && !["morning", "security/ALDR.S"].includes(v)) continue;
      await page.goto(`${base}/#/${v}`, { waitUntil: "networkidle" });
      await page.waitForTimeout(500);
      await page.screenshot({ path: `${out}/${sz}-${theme}-${v.replace("/", "_")}.png`, fullPage: sz === "phone" ? false : true });
    }
    await ctx.close();
  }
}
await browser.close();
console.log(errors.length ? errors.join("\n") : "no console errors");
