import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const FILES = [
  "src/pages/connected/report/IssuerFrontPage.tsx",
  "src/pages/connected/start/DocumentsStep.tsx",
  "src/pages/connected/start/ReviewSheet.tsx",
];

describe("small-strong utility name", () => {
  it.each(FILES)("%s uses text-text-small-strong, the only generated utility", (file) => {
    const source = readFileSync(join(process.cwd(), file), "utf8");
    expect(source.match(/(?<!text-)text-small-strong/gu)).toBeNull();
  });
});
