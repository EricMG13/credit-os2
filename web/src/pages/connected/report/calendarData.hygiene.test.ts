import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const withoutComments = (source: string) =>
  source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[\s;{(,])\/\/.*$/gm, "$1");

function importSpecifiers(relativePath: string) {
  const source = readFileSync(path.resolve(import.meta.dirname, relativePath), "utf8");
  const code = withoutComments(source);
  const found: string[] = [];
  for (const match of code.matchAll(/(?:\bfrom\s+|\bimport\s*\(?\s*)["']([^"']+)["']/g)) {
    const spec = match[1];
    if (spec) found.push(spec);
  }
  return found;
}

const isUiOrComponentImport = (spec: string) =>
  spec === "react" ||
  spec.startsWith("react/") ||
  spec === "@untitledui/icons" ||
  spec.startsWith("@untitledui/icons/") ||
  spec.startsWith("@/components/") ||
  /(?:^|\/)(?:EventLane|Calendar)(?:\.tsx?)?$/.test(spec);

const isCalendarDataImport = (spec: string) => /(?:^|\/)calendarData(?:\.ts)?$/.test(spec);
const isCalendarComponentImport = (spec: string) => /(?:^|\/)Calendar(?:\.tsx?)?$/.test(spec);

describe("calendar data module hygiene", () => {
  it.each(["../visuals/eventRecords.ts", "./calendarData.ts"])(
    "%s has no React, UI, component, EventLane, or Calendar imports",
    (relativePath) => {
      const specs = importSpecifiers(relativePath);
      expect(specs.length).toBeGreaterThan(0);
      expect(specs.filter(isUiOrComponentImport)).toEqual([]);
    },
  );

  it.each(["../libraryRows/nextEvent.ts", "./overview/DatesRow.tsx"])(
    "%s imports from calendarData and not Calendar",
    (relativePath) => {
      const specs = importSpecifiers(relativePath);
      expect(specs.some(isCalendarDataImport)).toBe(true);
      expect(specs.filter(isCalendarComponentImport)).toEqual([]);
    },
  );
});
