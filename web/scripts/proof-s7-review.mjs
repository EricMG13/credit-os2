import assert from "node:assert/strict";
import path from "node:path";

// AK-62: a run built to trip D666 draws the label and both figures on Overview and Deliverables.
const WANT = ["proposed · to review", "CP-2 Liquidity level 2", "CP-2D Months to Empty 11"];

export async function checkS7Review({ context, endpoint, run, artifacts, channel }) {
  const records = [];
  for (const name of ["overview", "deliverables"]) {
    const page = await context.newPage();
    await page.goto(new URL(`/report/${encodeURIComponent(run)}#${name}`, endpoint).href);
    const mark = page.locator('[data-recommendation-review="to-review"]').first();
    await mark.waitFor({ state: "visible" });
    const text = (await mark.innerText())
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    assert.deepEqual(text, WANT, `${name} draws the label and both figures`);
    const shot = path.join(artifacts, `${channel}-s7-${name}.png`);
    await page.screenshot({ path: shot, fullPage: true });
    records.push({ name, url: page.url(), viewport: page.viewportSize(), text, at: new Date() });
    await page.close();
  }
  return records;
}
