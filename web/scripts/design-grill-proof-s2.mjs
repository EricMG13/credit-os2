import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";

const CASES = [
  ["light", 1440],
  ["dim", 1440],
  ["dark", 1440],
  ["light", 1024],
  ["light", 1280],
];

async function readInspectState(inspect) {
  return inspect.evaluate((node) => {
    const root = getComputedStyle(document.documentElement);
    const css = getComputedStyle(node);
    const before = getComputedStyle(node, "::before");
    const icon = node.querySelector('svg[data-icon="leading"]');
    const box = node.getBoundingClientRect();
    const toRgb = (varName) => {
      const hex = root.getPropertyValue(varName).trim();
      if (!/^#[0-9a-f]{6}$/iu.test(hex)) throw new Error(`Invalid hex for ${varName}: ${hex}`);
      const n = Number.parseInt(hex.slice(1), 16);
      return `rgb(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255})`;
    };
    return {
      disabled: node.disabled,
      opacity: css.opacity,
      backgroundColor: css.backgroundColor,
      color: css.color,
      boxShadow: css.boxShadow,
      borderWidth: before.borderTopWidth,
      borderStyle: before.borderTopStyle,
      borderColor: before.borderTopColor,
      iconColor: icon ? getComputedStyle(icon).color : null,
      iconHidden: icon?.getAttribute("aria-hidden") ?? null,
      width: box.width,
      height: box.height,
      overflowX: document.documentElement.scrollWidth > window.innerWidth,
      tokens: {
        surfaceSubtle: toRgb("--color-surface-subtle"),
        textDisabled: toRgb("--color-text-disabled"),
        borderSubtle: toRgb("--color-border-subtle"),
        actionSubtle: toRgb("--color-action-subtle"),
        pastelBlueInk: toRgb("--color-pastel-blue-ink"),
        successEdge: toRgb("--color-success-edge"),
      },
    };
  });
}

async function waitForInspectSettled(page, disabled) {
  await page.waitForFunction((wantDisabled) => {
    const btn = [...document.querySelectorAll("button")].find(
      (b) => b.textContent?.trim() === "Inspect documents",
    );
    if (!btn || btn.disabled !== wantDisabled) return false;
    const token = wantDisabled ? "--color-surface-subtle" : "--color-action-subtle";
    const hex = getComputedStyle(document.documentElement).getPropertyValue(token).trim();
    if (!/^#[0-9a-f]{6}$/iu.test(hex)) {
      throw new Error(`Invalid hex for ${token}: ${hex}`);
    }
    const n = Number.parseInt(hex.slice(1), 16);
    const wantBg = `rgb(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255})`;
    const settled = !document
      .getAnimations()
      .some((anim) => anim.playState === "running" && btn.contains(anim.effect?.target ?? null));
    return settled && getComputedStyle(btn).backgroundColor === wantBg;
  }, disabled);
}

export async function checkDesignGrillS2({ context, endpoint, artifacts, channel }) {
  const filing = await readFile(
    path.resolve(import.meta.dirname, "../../proof/northbridge-filing.txt"),
  );
  const results = [];
  for (const [theme, width] of CASES) {
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
      await page.goto(new URL("/start", endpoint).href);
      await page.locator(`html[data-theme="${theme}"]`).waitFor();
      const inspect = page.getByRole("button", { name: "Inspect documents", exact: true });
      await inspect.waitFor();
      await page.evaluate(() => document.fonts.ready);
      await waitForInspectSettled(page, true);
      const before = await readInspectState(inspect);
      assert.equal(before.disabled, true);
      assert.equal(before.opacity, "1");
      assert.equal(before.backgroundColor, before.tokens.surfaceSubtle);
      assert.equal(before.color, before.tokens.textDisabled);
      assert.equal(before.iconColor, before.tokens.textDisabled);
      assert.equal(before.iconHidden, "true");
      assert.equal(before.borderWidth, "1px");
      assert.equal(before.borderStyle, "solid");
      assert.equal(before.borderColor, before.tokens.borderSubtle);
      assert.equal(before.boxShadow, "none");
      assert.equal(before.overflowX, false);
      await page.screenshot({
        path: path.join(artifacts, `${channel}-dg-s2-${theme}-${width}-before.png`),
      });

      await page.getByLabel("Documents", { exact: true }).setInputFiles({
        name: "northbridge-filing.txt",
        mimeType: "text/plain",
        buffer: filing,
      });
      await waitForInspectSettled(page, false);
      const after = await readInspectState(inspect);
      assert.equal(after.disabled, false);
      assert.equal(after.opacity, "1");
      assert.equal(after.backgroundColor, after.tokens.actionSubtle);
      assert.equal(after.color, after.tokens.pastelBlueInk);
      assert.equal(after.iconColor, after.tokens.pastelBlueInk);
      assert.equal(after.iconHidden, "true");
      assert.equal(after.borderWidth, "1px");
      assert.equal(after.borderStyle, "solid");
      assert.equal(after.borderColor, after.tokens.successEdge);
      assert.equal(after.boxShadow, "none");
      assert.equal(after.overflowX, false);
      assert.ok(Math.abs(after.width - before.width) < 0.5, "zero width shift");
      assert.ok(Math.abs(after.height - before.height) < 0.5, "zero height shift");
      await page.screenshot({
        path: path.join(artifacts, `${channel}-dg-s2-${theme}-${width}-after.png`),
      });
      results.push({ theme, width, before, after });
    } finally {
      await page.close();
    }
  }
  return results;
}
