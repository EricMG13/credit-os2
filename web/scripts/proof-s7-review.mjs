import assert from "node:assert/strict";

const WANT = [
  "Recommendation",
  "proposed · to review",
  "Liquidity scored 2 of 5",
  "11 months to empty, from the Liquidity module",
];

export async function checkNoReview(page, open) {
  const response = page.waitForResponse(/\/recommendation-review\.json$/u);
  const [reply] = await Promise.all([response, open.click()]);
  assert.deepEqual((await reply.json()).contradictions, []);
  assert.equal(await page.locator("[data-recommendation-review]").count(), 0);
}

export async function checkS7Review(context, endpoint, run, prefix) {
  const records = [];
  for (const name of ["overview", "deliverables"]) {
    const page = await context.newPage();
    await page.goto(new URL(`/report/${encodeURIComponent(run)}#${name}`, endpoint).href);
    const mark = page.locator('[data-recommendation-review="to-review"]').first();
    await mark.waitFor({ state: "visible" });
    const text = (await mark.innerText()).trim().split(/\s*\n\s*/u);
    assert.deepEqual(text, WANT, `${name} draws the label and both figures`);
    const download = page.getByRole("link", { name: /^Credit Snapshot/ });
    if (name === "deliverables") assert.doesNotMatch(await download.ariaSnapshot(), /to review/u);
    await page.screenshot({ path: `${prefix}-s7-${name}.png`, fullPage: true });
    records.push({ name, text });
  }
  return records;
}
