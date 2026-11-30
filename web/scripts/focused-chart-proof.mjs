import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import path from "node:path";

// Dates are supplied in source chronology. Sorting the measured X positions would mask reversals.
export async function orderedMarks(namedMarks) {
  const positions = [];
  for (const [period, mark] of namedMarks) {
    await mark.waitFor();
    const box = await mark.boundingBox();
    assert.ok(box && box.width > 0 && box.height > 0, `visible mark for ${period}`);
    const x = box.x + box.width / 2;
    assert.ok(
      !positions.length || x > positions.at(-1).x,
      `${period} must lie to the right of the previous date`,
    );
    positions.push({ period, x });
  }
  return positions;
}

export async function checkChartWidths(page, chart, artifacts, channel, name, inspect) {
  const desktop = page.viewportSize();
  try {
    for (const viewport of [desktop, { width: 390, height: 844 }]) {
      await page.setViewportSize(viewport);
      await chart.scrollIntoViewIfNeeded();
      await page.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
      );
      const stem = path.join(artifacts, `${channel}-${name}-${viewport.width}`);
      const dom = await chart.evaluate((node) => node.outerHTML);
      await page.screenshot({ path: `${stem}.png` });
      let measurements;
      try {
        measurements = await inspect();
      } catch (error) {
        await writeFile(
          `${stem}.json`,
          JSON.stringify({ viewport, dom, failure: String(error) }, null, 2),
        );
        throw error;
      }
      await writeFile(`${stem}.json`, JSON.stringify({ viewport, dom, measurements }, null, 2));
    }
  } finally {
    await page.setViewportSize(desktop);
  }
}

export async function checkPortfolioWall(page, artifacts, channel) {
  const issuer = "Northbridge Synthetic Group";
  const years = [2029, 2027, 2028, 2032, 2030, 2031, 2036, 2033, 2035, 2034, 2037, 2038];
  const weights = new Map([
    [2027, 0.04],
    [2028, 0],
    [2030, 0.012345],
    [2031, 0.012345],
  ]);
  const csv = [
    "issuer,weightPct,rating,seniority,currency,maturityYear",
    ...years.map((year) => `${issuer},${weights.get(year) ?? 1},BB,Senior,USD,${year}`),
    `${issuer},1.5,BB,Senior,USD,`,
  ].join("\n");
  await page.getByLabel("Upload holdings CSV or JSON", { exact: true }).setInputFiles({
    name: "synthetic-maturities.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(csv),
  });
  const walls = page.getByRole("region", { name: "Portfolio single-currency maturity walls" });
  await walls.getByText("Unscheduled maturity: 1.5%", { exact: true }).waitFor();
  const chart = walls.getByRole("img", { name: "USD maturity wall by year" });
  const frame = walls.getByRole("region", { name: "USD maturity wall, scrolls sideways" });
  const orderedYears = [...years].sort((a, b) => a - b);
  await checkChartWidths(page, frame, artifacts, channel, "portfolio-wall", async () => {
    await frame.evaluate((node) => {
      node.scrollLeft = 0;
    });
    assert.equal(await chart.locator("[data-maturity-year]").count(), years.length);
    const positions = await orderedMarks(
      orderedYears.map((year) => [
        year,
        chart.locator(`[data-maturity-year="${year}"] [data-part="year"]`),
      ]),
    );
    const zero = chart.locator('[data-maturity-year="2028"]');
    assert.equal(await zero.locator('[data-part="value"]').textContent(), "0.0%");
    assert.equal(await zero.locator("rect").getAttribute("height"), "0");
    await walls.getByText(`0.04% (${issuer})`, { exact: true }).waitFor();
    for (const [year, label] of [
      [2027, "0.04%"],
      [2029, "1.0%"],
    ]) {
      const bucket = chart.locator(`[data-maturity-year="${year}"]`);
      const bar = bucket.locator("rect");
      assert.equal(await bucket.locator('[data-part="value"]').textContent(), label);
      assert.equal(await bar.locator("title").textContent(), `USD ${year}: ${label} (${issuer})`);
      const box = await bar.boundingBox();
      assert.ok(box && box.height > 0);
      assert.ok(
        Math.abs(box.x + box.width / 2 - positions.find((point) => point.period === year).x) < 1,
      );
    }
    const dimensions = await frame.evaluate((node) => {
      node.scrollLeft = node.scrollWidth;
      const result = {
        scrolled: node.scrollLeft,
        content: node.scrollWidth,
        frame: node.clientWidth,
        document: document.documentElement.scrollWidth,
        viewport: window.innerWidth,
      };
      node.scrollLeft = 0;
      return result;
    });
    assert.ok(
      dimensions.content > dimensions.frame && dimensions.scrolled > 0,
      "the chart scrolls internally",
    );
    assert.equal(
      dimensions.document,
      dimensions.viewport,
      "the long maturity wall must fit the page",
    );
    const [first, second] = [2030, 2031].map((year) =>
      chart.locator(`[data-maturity-year="${year}"] [data-part="value"]`),
    );
    assert.equal(await first.textContent(), "0.012345%");
    assert.equal(await second.textContent(), "0.012345%");
    const left = await first.boundingBox();
    const right = await second.boundingBox();
    assert.ok(left && right);
    assert.ok(
      left.x + left.width <= right.x,
      "adjacent fractional labels must fit their chart slots",
    );
    const width = page.viewportSize().width;
    if (width === 390) {
      await second.scrollIntoViewIfNeeded();
      await page.screenshot({
        path: path.join(artifacts, `${channel}-portfolio-fractional-390.png`),
      });
    }
    return { positions, dimensions, fractionalLabels: { left, right } };
  });
}
