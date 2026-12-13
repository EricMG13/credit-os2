import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import ts from "typescript";

const web = path.resolve(import.meta.dirname, "..");
const sources = path.join(web, "src");
const probe = "motion/probe/";
const allowedAnimateUI = /^(provider|primitives\/(react-aria\/.+|effects\/.+|scroll-progress))$/u;
const timing = new Set(["duration", "delay", "ease", "delayChildren", "repeatDelay"]);
const motionFactories = new Set(["motion", "m"]);

function checkImport(value, file) {
  if (
    /radix-ui|base-ui|primitives\/cursor|animate-view/u.test(value) ||
    /^@animate-ui\/react\/primitives\/(effects\/theme-toggler|react-aria\/tag-group)(\/|$)/u.test(
      value,
    )
  )
    return `Forbidden motion import: ${value}`;
  if (
    (value.startsWith("@animate-ui/react") &&
      !allowedAnimateUI.test(value.slice("@animate-ui/react/".length))) ||
    (/^(?:motion|motion-dom|motion-utils|framer-motion)(?:\/|$)/u.test(value) &&
      value !== "motion/react")
  ) {
    return `Unsupported motion import: ${value}`;
  }
  const target = value.startsWith(".")
    ? path.posix.normalize(path.posix.join(path.posix.dirname(file), value))
    : path.posix.normalize(value.replace(/^(?:@\/|\/?(?:web\/)?src\/)/u, ""));
  if (!file.startsWith(probe) && (target === "motion/probe" || target.startsWith(probe)))
    return `Product code cannot import motion/probe: ${value}`;
}

function motionNames(source) {
  const aliases = new Map();
  const namespaces = new Set();
  for (const node of source.statements) {
    if (!ts.isImportDeclaration(node)) continue;
    const fromMotion = node.moduleSpecifier.text === "motion/react";
    const bindings = node.importClause?.namedBindings;
    if (fromMotion && bindings && ts.isNamespaceImport(bindings))
      namespaces.add(bindings.name.text);
    if (!bindings || !ts.isNamedImports(bindings)) continue;
    for (const { name, propertyName } of bindings.elements) {
      const canonical = propertyName?.text ?? name.text;
      if (fromMotion || canonical === "mountInitial") aliases.set(name.text, canonical);
    }
  }
  // `ns.X` from `import * as ns from "motion/react"` is X. Re-bound names are not followed.
  // Keep checking canonical names when a source snippet has no imports.
  return (name) => {
    const [head, member, ...rest] = name.split(".");
    if (member && !rest.length && namespaces.has(head)) return member;
    return aliases.get(name) ?? name;
  };
}

function checkJsx(node, motionName) {
  const tag = node.tagName.getText();
  const attr = (name) =>
    node.attributes.properties.find(
      (prop) => ts.isJsxAttribute(prop) && prop.name.getText() === name,
    );
  if (motionName(tag) === "AnimatePresence") {
    if (node.attributes.properties.some(ts.isJsxSpreadAttribute))
      return "AnimatePresence cannot spread props that may set mode; use explicit props";
    const mode = attr("mode")?.initializer;
    const value = mode && (ts.isJsxExpression(mode) ? mode.expression : mode);
    if (attr("mode") && !(value && ts.isStringLiteralLike(value) && value.text === "sync"))
      return `AnimatePresence mode ${value?.getText() ?? "(empty)"} is forbidden; use sync`;
  }
  if (
    !ts.isPropertyAccessExpression(node.tagName) ||
    !motionFactories.has(motionName(node.tagName.expression.getText()))
  )
    return;
  if (node.attributes.properties.some(ts.isJsxSpreadAttribute))
    return "D723: motion elements cannot spread props that may set initial; use explicit props";
  if (!attr("data-motion")) return `${tag} requires data-motion`;
  const initial = attr("initial");
  if (!initial) return;
  const value = initial.initializer;
  const expression = value && ts.isJsxExpression(value) ? value.expression : undefined;
  if (
    expression?.kind !== ts.SyntaxKind.FalseKeyword &&
    !(
      expression &&
      ts.isCallExpression(expression) &&
      motionName(expression.expression.getText()) === "mountInitial"
    )
  ) {
    return "D723: initial must be false or use mountInitial(...)";
  }
}

function isSkipFlag(node, motionName) {
  if (ts.isPropertyAccessExpression(node))
    return (
      node.name.text === "skipAnimations" &&
      motionName(node.expression.getText()) === "MotionGlobalConfig"
    );
  return (
    ts.isElementAccessExpression(node) &&
    ts.isStringLiteralLike(node.argumentExpression) &&
    node.argumentExpression.text === "skipAnimations" &&
    motionName(node.expression.getText()) === "MotionGlobalConfig"
  );
}

function isTimingLiteral(value) {
  while (
    ts.isAsExpression(value) ||
    ts.isTypeAssertionExpression(value) ||
    ts.isSatisfiesExpression(value) ||
    ts.isParenthesizedExpression(value)
  ) {
    value = value.expression;
  }
  return (
    ts.isLiteralExpression(value) ||
    ts.isArrayLiteralExpression(value) ||
    ts.isTemplateExpression(value) ||
    ts.isPrefixUnaryExpression(value)
  );
}

function checkNode(node, file, motionName, shorthandInitializer) {
  if (ts.isIdentifier(node) && node.text === "AnimateView") return "AnimateView is forbidden";
  if (ts.isIdentifier(node) || ts.isPropertyAccessExpression(node)) {
    const name = motionName(node.getText());
    if (name === "animateView" || name === "ViewTransitionBuilder") return `${name} is forbidden`;
  }
  if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) {
    const specifier = node.moduleSpecifier;
    if (specifier && ts.isStringLiteralLike(specifier)) return checkImport(specifier.text, file);
  }
  if (ts.isCallExpression(node) && node.expression.kind === ts.SyntaxKind.ImportKeyword) {
    const [specifier] = node.arguments;
    if (specifier && ts.isStringLiteralLike(specifier)) return checkImport(specifier.text, file);
  }
  if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
    const { name, expression } = node.expression;
    if (name.text === "create" && !file.startsWith(probe)) {
      const factory = motionName(expression.getText());
      if (motionFactories.has(factory))
        return `${factory}.create is forbidden in product code; use a marked Motion JSX element`;
    }
  }
  if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node))
    return checkJsx(node, motionName);
  if (
    ts.isBinaryExpression(node) &&
    isSkipFlag(node.left, motionName) &&
    node.operatorToken.kind >= ts.SyntaxKind.FirstAssignment &&
    node.operatorToken.kind <= ts.SyntaxKind.LastAssignment &&
    (node.operatorToken.kind !== ts.SyntaxKind.EqualsToken ||
      node.right.kind !== ts.SyntaxKind.TrueKeyword)
  ) {
    return "MotionGlobalConfig.skipAnimations can only be assigned true";
  }
  // Resolve direct timing properties and local shorthand bindings. Spreads are not resolved.
  if (
    file !== "motion/tokens.ts" &&
    (ts.isPropertyAssignment(node) || ts.isShorthandPropertyAssignment(node)) &&
    (ts.isIdentifier(node.name) || ts.isStringLiteralLike(node.name)) &&
    timing.has(node.name.text)
  ) {
    const value = ts.isPropertyAssignment(node) ? node.initializer : shorthandInitializer(node);
    if (value && isTimingLiteral(value))
      return `Put the ${node.name.text} literal in motion/tokens.ts`;
  }
}

test("application motion follows the CSP, print, reduced-motion and timing rules", () => {
  const issues = [];
  for (const entry of readdirSync(sources, { recursive: true, withFileTypes: true })) {
    if (
      !entry.isFile() ||
      !/\.[cm]?[jt]sx?$/u.test(entry.name) ||
      /\.(?:test|spec)\./u.test(entry.name)
    )
      continue;
    const absolute = path.join(entry.parentPath, entry.name);
    const file = path.relative(sources, absolute).split(path.sep).join("/");
    const source = ts.createSourceFile(
      file,
      readFileSync(absolute, "utf8"),
      ts.ScriptTarget.Latest,
      true,
    );
    const motionName = motionNames(source);
    let checker;
    function shorthandInitializer(node) {
      const options = { allowJs: true, noResolve: true, noLib: true, types: [] };
      checker ??= ts
        .createProgram([file], options, {
          ...ts.createCompilerHost(options),
          getSourceFile: () => source,
        })
        .getTypeChecker();
      const declaration = checker.getShorthandAssignmentValueSymbol(node)?.valueDeclaration;
      if (declaration && ts.isVariableDeclaration(declaration)) return declaration.initializer;
    }
    function visit(node) {
      const issue = checkNode(node, file, motionName, shorthandInitializer);
      if (issue) {
        const { line } = source.getLineAndCharacterOfPosition(node.getStart(source));
        issues.push(`${file}:${line + 1}: ${issue}`);
      }
      ts.forEachChild(node, visit);
    }
    visit(source);
  }
  assert.equal(issues.length, 0, issues.join("\n"));
});

test("the unshipped probe uses the connected CSP byte for byte", () => {
  const csp = (file) =>
    readFileSync(path.join(web, file), "utf8").match(
      /<meta\s+http-equiv="Content-Security-Policy"[^>]*>/gu,
    );
  const connected = csp("connected.html");
  assert.equal(connected?.length, 1);
  assert.deepEqual(csp(`src/${probe}index.html`), connected);
});
