// The built front page (plan rows KW1.1 noscript, KW1.3 and KW1.4). It reads web/dist, so the
// build must have run; a missing file fails the test, it never skips it.
import assert from "node:assert/strict";
import { existsSync, lstatSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import ts from "typescript";

const web = path.resolve(import.meta.dirname, "..");
const dist = path.join(web, "dist");
const page = path.join(dist, "front.html");
const assetsDir = path.join(dist, "front-assets");
const keys = path.join(web, "src", "front", "keys");

// Spec section 7, "Policy": the meta carries exactly this string.
const POLICY =
  "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'";
const ASSET_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*\.(?:js|css|woff2|svg)$/u;
const MAX_ASSETS = 16;

const copy = JSON.parse(readFileSync(path.join(keys, "panel-copy.json"), "utf8"));
const forbidden = JSON.parse(readFileSync(path.join(keys, "forbidden-terms.json"), "utf8")).terms;

function built() {
  assert.ok(existsSync(page), "web/dist/front.html is missing: run npm --prefix web run build");
  assert.ok(
    existsSync(assetsDir),
    "web/dist/front-assets is missing: run npm --prefix web run build",
  );
  const html = readFileSync(page, "utf8");
  const assets = readdirSync(assetsDir).sort();
  return {
    html,
    assets,
    texts: [
      { name: "front.html", text: html },
      ...assets.map((name) => ({
        name: `front-assets/${name}`,
        text: readFileSync(path.join(assetsDir, name), "utf8"),
      })),
    ],
  };
}

// A money amount in a script is looked for in its string literals: React's minified code names
// variables `$0`, `$1`, which the pattern would take for an amount. Pages and sheets are read whole.
function stringLiterals(name, text) {
  const out = [];
  const visit = (node) => {
    if (
      ts.isStringLiteralLike(node) ||
      node.kind === ts.SyntaxKind.TemplateHead ||
      node.kind === ts.SyntaxKind.TemplateMiddle ||
      node.kind === ts.SyntaxKind.TemplateTail
    )
      out.push(node.text);
    ts.forEachChild(node, visit);
  };
  visit(ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true));
  return out;
}

const MONEY = /[$£€¥]\s*\d/u;
const moneyIn = (name, text) =>
  name.endsWith(".js")
    ? stringLiterals(name, text).some((one) => MONEY.test(one))
    : MONEY.test(text);
const withoutComments = (html) => html.replace(/<!--[\s\S]*?-->/gu, "");
const squash = (text) => text.replace(/\s+/gu, " ").trim();
const policyMetas = (html) =>
  [...withoutComments(html).matchAll(/<meta\b[^>]*>/giu)].filter((match) =>
    /http-equiv\s*=\s*["']?content-security-policy/iu.test(match[0]),
  );
const policyMentions = (html) =>
  (withoutComments(html).match(/content-security-policy/giu) ?? []).length;

test("front page: the scripts-off sentence is in a noscript element", () => {
  const { html } = built();
  const blocks = [
    ...withoutComments(html).matchAll(/<noscript\b[^>]*>([\s\S]*?)<\/noscript>/giu),
  ].map((match) => squash(match[1].replace(/<[^>]*>/gu, "")));
  assert.ok(blocks.includes(copy.messages.noscript), `noscript blocks: ${JSON.stringify(blocks)}`);
});

test("front build: no internal identifier, application path, vendor name or amount", () => {
  const { texts } = built();
  const problems = [];
  for (const { name, text } of texts) {
    if (/CP-[A-Z0-9]/u.test(text)) problems.push(`${name}: CP- identifier`);
    for (const path_ of ["/connected/", "/api/", "/signal/"])
      if (text.includes(path_)) problems.push(`${name}: ${path_}`);
    const lower = text.toLowerCase();
    for (const term of forbidden) if (lower.includes(term)) problems.push(`${name}: term ${term}`);
    if (/\b(?:USD|EUR|GBP)\s*\d/u.test(text)) problems.push(`${name}: currency code and number`);
    if (moneyIn(name, text)) problems.push(`${name}: currency symbol and number`);
  }
  assert.deepEqual(problems, []);
});

test("front page: one policy meta with exactly the spec's string", () => {
  const { html } = built();
  const metas = policyMetas(html);
  assert.equal(metas.length, 1);
  assert.equal(policyMentions(html), 1, "the policy name appears once, in the meta");
  assert.equal(/\bcontent\s*=\s*"([^"]*)"/iu.exec(metas[0][0])?.[1], POLICY);
});

test("front page: no data: URL, no style element, no style attribute", () => {
  const html = withoutComments(built().html);
  assert.doesNotMatch(html, /(?:^|["'=(\s])data:/iu);
  assert.doesNotMatch(html, /<style[\s>]/iu);
  assert.doesNotMatch(html, /\sstyle\s*=/iu);
});

test("front build: the other entries are still built", () => {
  for (const name of ["index.html", "connected.html"])
    assert.ok(existsSync(path.join(dist, name)), `web/dist/${name} is missing`);
});

test("front assets: at most 16 regular files, each with a servable name", () => {
  const { assets } = built();
  assert.ok(assets.length > 0, "web/dist/front-assets is empty");
  assert.ok(assets.length <= MAX_ASSETS, `${assets.length} front assets`);
  for (const name of assets) {
    assert.match(name, ASSET_NAME, name);
    assert.ok(lstatSync(path.join(assetsDir, name)).isFile(), `${name} is not a regular file`);
  }
});

test("the checks themselves fail on small bad samples", () => {
  // 8: one literal alone is judged; "$" and "1" in separate literals are not an amount.
  assert.equal(moneyIn("a.js", 'f("$", "1"); var $0 = 1;'), false);
  assert.equal(moneyIn("a.js", 'f("cost $ 5")'), true);
  assert.equal(moneyIn("a.html", "<p>€ 5</p>"), true);
  // 9: a comment does not hide or fake a policy; case and white space are tolerated.
  const meta = '<meta http-equiv="Content-Security-Policy" content="x">';
  assert.equal(policyMetas(`<!-- ${meta} -->`).length, 0);
  assert.equal(policyMentions(`${meta}<!-- Content-Security-Policy -->`), 1);
  assert.equal(policyMentions(`${meta}<script>"content-security-policy"</script>`), 2);
  assert.equal(policyMetas('<META HTTP-EQUIV="content-security-policy" CONTENT="x">').length, 1);
  assert.equal(squash("Credit OS needs\n   JavaScript to sign in."), copy.messages.noscript);
  assert.equal(withoutComments("<!-- <style> -->ok"), "ok");
});
