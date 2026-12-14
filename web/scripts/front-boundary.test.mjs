// The front entry's source boundary (plan rows KW1.2 and KW1.6) and the frozen copy keys.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
  statSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import ts from "typescript";

const web = path.resolve(import.meta.dirname, "..");
const front = path.join(web, "src", "front");
const entry = path.join(front, "main.tsx");
// Real paths on both sides, so a link inside the folder that points out of it counts as outside.
const inside = (folder, file) => {
  const relative = path.relative(realpathSync(folder), realpathSync(file));
  return !relative.startsWith("..") && !path.isAbsolute(relative);
};
const SCRIPT = /\.[cm]?[jt]sx?$/u;
const TEST_FILE = /\.(?:test|spec)\./u;
const EXTENSIONS = ["", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".css", ".json"];
const INDEXES = ["index.ts", "index.tsx", "index.js"];
// react and react-dom, with their sub-paths (react-dom/client, react/jsx-runtime), and nothing else.
const ALLOWED_PACKAGE = /^(?:react|react-dom)(?:\/[A-Za-z0-9._-]+)*$/u;

const KEY_DIGESTS = {
  "panel-copy.json": "8965685ee24b9256a5fe802bc32d1f33b6a9c7fb2622b9b2742bb7bdf542cf79",
  "forbidden-terms.json": "2d0f6cb557c3fc79b4712693ab676899b38f1265059e0193d03eaeb53564fd5f",
};

const dotSegment = (value) => value.split("/").some((part) => part === "." || part === "..");

function parse(file) {
  return ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true);
}

function specifiers(source) {
  const found = [];
  const visit = (node) => {
    if (
      (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) &&
      node.moduleSpecifier &&
      ts.isStringLiteralLike(node.moduleSpecifier)
    )
      found.push(node.moduleSpecifier.text);
    else if (
      ts.isImportEqualsDeclaration(node) &&
      ts.isExternalModuleReference(node.moduleReference) &&
      ts.isStringLiteralLike(node.moduleReference.expression)
    )
      found.push(node.moduleReference.expression.text);
    else if (ts.isCallExpression(node)) {
      const dynamic = node.expression.kind === ts.SyntaxKind.ImportKeyword;
      const callee = node.expression.getText(source);
      if (/^import\.meta\.(?:glob|globEager)$/u.test(callee) || callee === "globEager")
        found.push("<glob>");
      const required = ts.isIdentifier(node.expression) && node.expression.text === "require";
      const [argument] = node.arguments;
      if (dynamic || required)
        found.push(argument && ts.isStringLiteralLike(argument) ? argument.text : "<computed>");
    } else if (
      ts.isNewExpression(node) &&
      ts.isIdentifier(node.expression) &&
      node.expression.text === "URL" &&
      node.arguments?.[1]?.getText(source) === "import.meta.url"
    )
      found.push(ts.isStringLiteralLike(node.arguments[0]) ? node.arguments[0].text : "<computed>");
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

const PAGE_LINKS = new Set(["/symbol.svg", "/src/front/main.tsx"]);
const PAGE_SCRIPT = '<script type="module" src="/src/front/main.tsx"></script>';

// front.html carries exactly one script, the front entry, and links to nothing else.
function pageProblems(html) {
  const problems = [];
  const scripts = html.match(/<script\b[^>]*>[\s\S]*?<\/script>|<script\b[^>]*>/giu) ?? [];
  if ((html.match(/<script/giu) ?? []).length !== 1 || scripts[0] !== PAGE_SCRIPT)
    problems.push("front.html must have exactly one script, the front entry");
  // A value may be quoted or bare.
  for (const match of html.matchAll(
    /\b(?:src|href)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))/giu,
  )) {
    const target = match[1] ?? match[2] ?? match[3];
    if (!PAGE_LINKS.has(target)) problems.push(`front.html links to ${target}`);
  }
  if (/<style\b/iu.test(html)) problems.push("front.html carries an inline style");
  return problems;
}

function resolveRelative(from, specifier) {
  const base = path.resolve(path.dirname(from), specifier.replace(/[?#].*$/u, ""));
  const candidates = [
    ...EXTENSIONS.map((extension) => base + extension),
    ...INDEXES.map((name) => path.join(base, name)),
  ];
  return candidates.find((candidate) => existsSync(candidate) && statSync(candidate).isFile());
}

function moduleGraph() {
  assert.ok(existsSync(entry), `the front entry ${path.relative(web, entry)} does not exist`);
  const seen = new Set();
  const problems = [];
  const queue = [entry];
  while (queue.length) {
    const file = queue.pop();
    if (seen.has(file)) continue;
    seen.add(file);
    const label = path.relative(web, file);
    if (!SCRIPT.test(file)) continue;
    for (const specifier of specifiers(parse(file))) {
      if (specifier === "<glob>") {
        problems.push(`${label}: import.meta.glob or globEager`);
      } else if (specifier === "<computed>") {
        problems.push(`${label}: an import whose path is not a literal`);
      } else if (specifier.startsWith(".")) {
        const target = resolveRelative(file, specifier);
        if (!target) problems.push(`${label}: ${specifier} does not resolve to a file`);
        else if (!inside(front, target)) problems.push(`${label}: ${specifier} leaves src/front`);
        else queue.push(target);
      } else if (!ALLOWED_PACKAGE.test(specifier) || dotSegment(specifier)) {
        problems.push(`${label}: imports ${specifier}`);
      }
    }
  }
  return { files: [...seen], problems };
}

function timingName(node, timing) {
  if (
    !(
      ts.isPropertyAssignment(node) ||
      ts.isShorthandPropertyAssignment(node) ||
      ts.isMethodDeclaration(node) ||
      ts.isGetAccessorDeclaration(node) ||
      ts.isSetAccessorDeclaration(node)
    ) ||
    !node.parent ||
    !ts.isObjectLiteralExpression(node.parent)
  )
    return undefined;
  const key = ts.isComputedPropertyName(node.name) ? node.name.expression : node.name;
  const text = ts.isIdentifier(key) && !ts.isComputedPropertyName(node.name) ? key.text : undefined;
  const literal = ts.isStringLiteralLike(key) ? key.text : undefined;
  const found = text ?? literal;
  return found && timing.has(found) ? found : undefined;
}

test("front entry: main.tsx reaches only src/front, react and react-dom", () => {
  const { files, problems } = moduleGraph();
  assert.deepEqual(problems, []);
  assert.ok(files.length > 0);
});

test("front page: one script, the front entry, and no other link", () => {
  assert.deepEqual(pageProblems(readFileSync(path.join(web, "front.html"), "utf8")), []);
});

test("front entry: style sheets have no @import and no url() outside /fonts/", () => {
  const { files } = moduleGraph();
  const sheets = new Set(files.filter((file) => file.endsWith(".css")));
  for (const entryItem of readdirSync(front, { recursive: true, withFileTypes: true }))
    if (entryItem.isFile() && entryItem.name.endsWith(".css"))
      sheets.add(path.join(entryItem.parentPath, entryItem.name));
  const problems = [];
  for (const sheet of sheets) {
    const label = path.relative(web, sheet);
    const text = readFileSync(sheet, "utf8").replace(/\/\*[\s\S]*?\*\//gu, "");
    if (/@import\b/iu.test(text)) problems.push(`${label}: @import`);
    for (const match of text.matchAll(/url\(\s*(['"]?)(.*?)\1\s*\)/giu))
      if (!match[2].startsWith("/fonts/") || dotSegment(match[2].replace(/[?#].*$/u, "")))
        problems.push(`${label}: url(${match[2]})`);
  }
  assert.deepEqual(problems, []);
});

test("front folder: no timing property in a script (the policy test cannot see these names here)", () => {
  assert.ok(existsSync(entry), `the front entry ${path.relative(web, entry)} does not exist`);
  const timing = new Set(["duration", "delay", "ease", "delayChildren", "repeatDelay"]);
  const problems = [];
  let scripts = 0;
  for (const item of readdirSync(front, { recursive: true, withFileTypes: true })) {
    if (!item.isFile() || !SCRIPT.test(item.name) || TEST_FILE.test(item.name)) continue;
    scripts += 1;
    const absolute = path.join(item.parentPath, item.name);
    const visit = (node) => {
      const name = timingName(node, timing);
      if (name) problems.push(`${path.relative(web, absolute)}: ${name}`);
      ts.forEachChild(node, visit);
    };
    visit(parse(absolute));
  }
  assert.ok(scripts > 0);
  assert.deepEqual(problems, []);
});

test("the copied key files are the frozen ones, byte for byte", () => {
  for (const [name, digest] of Object.entries(KEY_DIGESTS)) {
    const file = path.join(front, "keys", name);
    assert.ok(existsSync(file), `${name} is missing from src/front/keys`);
    assert.equal(createHash("sha256").update(readFileSync(file)).digest("hex"), digest, name);
  }
});

test("the checks themselves fail on small bad samples", () => {
  const found = (code) => {
    const names = [];
    const source = ts.createSourceFile("x.ts", code, ts.ScriptTarget.Latest, true);
    const timing = new Set(["duration", "delay", "ease", "delayChildren", "repeatDelay"]);
    const visit = (node) => {
      const name = timingName(node, timing);
      if (name) names.push(name);
      ts.forEachChild(node, visit);
    };
    visit(source);
    return names;
  };
  assert.deepEqual(found("const a = { duration: 1 };"), ["duration"]);
  assert.deepEqual(found('const a = { ["duration"]: 1 };'), ["duration"]);
  assert.deepEqual(found('const a = { "delay": 1 };'), ["delay"]);
  assert.deepEqual(found("const a = { get duration() { return 1; } };"), ["duration"]);
  assert.deepEqual(found("const a = { other: 1 };"), []);
  const globs = specifiers(
    ts.createSourceFile(
      "x.ts",
      "import.meta.glob('./*'); import.meta.globEager('./*');",
      ts.ScriptTarget.Latest,
      true,
    ),
  );
  assert.deepEqual(globs, ["<glob>", "<glob>"]);
  assert.equal(dotSegment("react/../vite"), true);
  assert.equal(dotSegment("/fonts/../x.woff2"), true);
  assert.equal(dotSegment("react-dom/client"), false);
});

test("the boundary checks judge links, new URL and the page itself", () => {
  const parseCode = (code) => ts.createSourceFile("x.ts", code, ts.ScriptTarget.Latest, true);
  assert.deepEqual(specifiers(parseCode("const u = new URL('./a.ts', import.meta.url);")), [
    "./a.ts",
  ]);
  assert.deepEqual(specifiers(parseCode("const u = new URL(name, import.meta.url);")), [
    "<computed>",
  ]);
  assert.deepEqual(specifiers(parseCode("const u = new URL('/x', base);")), []);

  const folder = mkdtempSync(path.join(os.tmpdir(), "front-boundary-"));
  try {
    mkdirSync(path.join(folder, "front"));
    writeFileSync(path.join(folder, "app.ts"), "export const a = 1;\n");
    writeFileSync(path.join(folder, "front", "own.ts"), "export const b = 1;\n");
    symlinkSync(path.join(folder, "app.ts"), path.join(folder, "front", "link.ts"));
    assert.equal(inside(path.join(folder, "front"), path.join(folder, "front", "own.ts")), true);
    assert.equal(inside(path.join(folder, "front"), path.join(folder, "front", "link.ts")), false);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }

  const page = readFileSync(path.join(web, "front.html"), "utf8");
  assert.ok(
    pageProblems(page.replace("</body>", '<script src="/x.js"></script></body>')).length > 0,
  );
  assert.ok(pageProblems(page.replace("/symbol.svg", "https://example.org/a.svg")).length > 0);
  // A link without quotes, and a style written into the page, are caught too.
  assert.ok(
    pageProblems(page.replace("</head>", "<link rel=stylesheet href=/src/index.css></head>"))
      .length > 0,
  );
  assert.ok(
    pageProblems(page.replace("</head>", "<style>body{color:red}</style></head>")).length > 0,
  );
});
