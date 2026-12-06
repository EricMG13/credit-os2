// The CI step that guards Fallow's coverage-output ignore names a Coverage source file. A file renamed
// without the step following it leaves the guard failing (or, worse, vacuous): the named file must exist.
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

const repo = path.join(import.meta.dirname, "../../../../..");

it("the Fallow guard in checks.yml names a Coverage source file that exists (R16-30)", () => {
  const workflow = readFileSync(path.join(repo, ".github/workflows/checks.yml"), "utf8");
  const named = [...workflow.matchAll(/index\("(src\/pages\/connected\/coverage\/[^"]+)"\)/gu)].map(
    (match) => match[1] ?? "",
  );
  expect(named).toEqual(["src/pages/connected/coverage/coverageMath.ts"]);
  for (const file of named) expect(existsSync(path.join(repo, "web", file))).toBe(true);
});
