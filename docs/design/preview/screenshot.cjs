// Full-page screenshot of one connected page. Usage:
//   node docs/design/preview/screenshot.cjs <path-and-hash> <out.png> [width] [--theme light|dark|dim]
// --theme stores that choice under credit-os:theme before the page loads and adds the measured
// <html data-theme> to the JSON as "theme"; any other value prints usage and exits 2.
// Example: node docs/design/preview/screenshot.cjs "/report/<run>#overview" /tmp/overview.png 1440
const { chromium } = require('playwright');
const ORIGIN = process.env.PREVIEW_ORIGIN || 'http://127.0.0.1:8765';
const USAGE = 'usage: screenshot.cjs <path-and-hash> <out.png> [width] [--theme light|dark|dim]';
(async () => {
  const args = process.argv.slice(2);
  const flag = args.indexOf('--theme');
  let theme;
  if (flag !== -1) {
    theme = args[flag + 1];
    args.splice(flag, 2);
    if (!['light', 'dark', 'dim'].includes(theme)) {
      console.error(USAGE);
      process.exit(2);
    }
  }
  const [target, out, width = '1440'] = args;
  const w = Number(width);
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: w, height: 1000 } });
  if (theme) await context.addInitScript((value) => window.localStorage.setItem('credit-os:theme', value), theme);
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e).slice(0, 300)));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text().slice(0, 300)));
  await page.goto(ORIGIN + target);
  await page.waitForTimeout(2500);
  const height = await page.evaluate(() => document.querySelector('main')?.scrollHeight ?? 1000);
  await page.setViewportSize({ width: w, height: Math.min(height + 80, 12000) });
  await page.waitForTimeout(800);
  await page.screenshot({ path: out });
  const measured = theme ? await page.evaluate(() => document.documentElement.dataset.theme ?? null) : undefined;
  console.log(JSON.stringify(theme ? { height, errors, theme: measured } : { height, errors }));
  await browser.close();
})();
