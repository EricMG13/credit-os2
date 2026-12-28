import { readFileSync } from "node:fs";
import path from "node:path";
import { createRef } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Button } from "@/components/base/buttons/button";
import { ButtonUtility } from "@/components/base/buttons/button-utility";
import type { IntakeView } from "./intake";
import { DocumentFields } from "./DocumentsStep";

afterEach(cleanup);

const hex = (digits: string): string => `#${digits}`;

const themeCss = readFileSync(
  path.resolve(import.meta.dirname, "../../../styles/theme.css"),
  "utf8",
).replace(/\r\n/g, "\n");

type Theme = "light" | "dark" | "dim";

function themeBlockBody(theme: Theme): string {
  const pattern =
    theme === "light"
      ? /@theme\s*\{([\s\S]*?)\n\}/
      : new RegExp(`:root\\[data-theme="${theme}"\\]\\s*\\{([^}]*)\\}`);
  const match = pattern.exec(themeCss);
  if (!match?.[1]) throw new Error(`Missing ${theme} block in theme.css`);
  return match[1];
}

function tokenHex(theme: Theme, token: string): string {
  const body = themeBlockBody(theme);
  const decl = new RegExp(`--color-${token}\\s*:\\s*(#[0-9a-f]{6})\\s*;`, "i").exec(body)?.[1];
  if (!decl) throw new Error(`Missing --color-${token} in ${theme}`);
  return decl.toLowerCase();
}

function contrastRatio(a: string, b: string): number {
  const lum = (value: string): number => {
    const [r = 0, g = 0, bl = 0] = [1, 3, 5].map((i) => {
      const c = Number.parseInt(value.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi = 0, lo = 0] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

function makeView(over: Partial<IntakeView> = {}): IntakeView {
  return {
    step: "documents",
    canRead: false,
    priorNote: "",
    issuerNotice: "",
    changeNotice: "",
    repeatedContent: new Map(),
    identity: { issuer_name: "", issuer_id: "" },
    issuerId: "",
    submittedBy: "",
    run: { as_of: "2025-12-31" },
    documentRows: [],
    inspected: new Map(),
    ignored: new Map(),
    shownDocs: [],
    read: false,
    inspections: 0,
    addFiles: vi.fn(),
    comparison: { name: "", holds: "", files: [], fileProblem: "" },
    standing: { problem: "", working: {}, notes: {} },
    publicFilings: { open: false, openPanel: vi.fn(), busy: false },
    discardDocument: vi.fn(),
    inspectDocuments: vi.fn(),
    ...over,
  } as unknown as IntakeView;
}

describe("AK-DG7: Shared Button & ButtonUtility disabled tokens across Light/Dim/Dark", () => {
  it.each(["light", "dim", "dark"] as const)(
    "keeps text-disabled >= 4.5:1 on surface-subtle and declares border-subtle in %s",
    (theme) => {
      const fg = tokenHex(theme, "text-disabled");
      const bg = tokenHex(theme, "surface-subtle");
      const border = tokenHex(theme, "border-subtle");
      expect(contrastRatio(fg, bg)).toBeGreaterThanOrEqual(4.5);
      expect(border).toMatch(/^#[0-9a-f]{6}$/);
    },
  );

  it("removes disabled:opacity-50 from Button and ButtonUtility with G-18 before: edges", () => {
    const buttonSource = readFileSync(
      path.resolve(import.meta.dirname, "../../../components/base/buttons/button.tsx"),
      "utf8",
    );
    const utilitySource = readFileSync(
      path.resolve(import.meta.dirname, "../../../components/base/buttons/button-utility.tsx"),
      "utf8",
    );
    expect(buttonSource).not.toContain("opacity-50");
    expect(utilitySource).not.toContain("opacity-50");

    render(
      <>
        <Button color="primary" isDisabled>
          Primary disabled
        </Button>
        <Button color="link-gray" isDisabled>
          Link disabled
        </Button>
        <ButtonUtility tooltip="Utility disabled" isDisabled />
      </>,
    );

    const primary = screen.getByRole("button", { name: "Primary disabled" });
    expect(primary).toHaveClass(
      "disabled:bg-surface-subtle",
      "disabled:text-text-disabled",
      "disabled:before:border-border-subtle",
      "disabled:before:mask-none",
    );
    expect(disallowedTokens(primary)).toEqual([]);

    const link = screen.getByRole("button", { name: "Link disabled" });
    expect(link).toHaveClass("disabled:text-text-disabled");
    expect(link).not.toHaveClass("disabled:bg-surface-subtle", "disabled:before:border");

    const utility = screen.getByRole("button", { name: "Utility disabled" });
    expect(utility).toHaveClass(
      "relative",
      "disabled:bg-surface-subtle",
      "disabled:text-text-disabled",
      "disabled:before:absolute",
      "disabled:before:inset-0",
      "disabled:before:rounded-md",
      "disabled:before:border",
      "disabled:before:border-border-subtle",
    );
    expect(disallowedTokens(utility, true)).toEqual([]);
  });
});

const SHADOW_OR_RING = /(^|:)(shadow|ring)(-|$)/;
const BORDER_ON_BOX = /(^|:)border(-|$)/;
const BEFORE_BORDER = /(^|:)before:border(-|$)/;
const LEGACY_TOKEN = /(^|:)(opacity-50|border-brand-\d+)$/;

function disallowedTokens(el: HTMLElement, checkBoxBorder = false): string[] {
  const tokens = el.className.split(/\s+/);
  return tokens.filter(
    (token) =>
      SHADOW_OR_RING.test(token) ||
      LEGACY_TOKEN.test(token) ||
      (checkBoxBorder && BORDER_ON_BOX.test(token) && !BEFORE_BORDER.test(token)),
  );
}

describe("AK-DG8: Inspect documents ready state with FileSearch02 & action-subtle", () => {
  it.each([
    ["light", "bfdbfe"],
    ["dark", "1e3a8a"],
    ["dim", "4f628a"],
  ] as const)(
    "gives action-subtle >= 6.1:1 ink contrast and theme-aware success-edge (%s)",
    (theme, expectedEdgeDigits) => {
      expect(tokenHex(theme, "success-edge")).toBe(hex(expectedEdgeDigits));
      const ratio = contrastRatio(
        tokenHex(theme, "pastel-blue-ink"),
        tokenHex(theme, "action-subtle"),
      );
      expect(ratio).toBeGreaterThanOrEqual(6.1);
    },
  );

  it("renders FileSearch02 icon and moves from disabled tokens to action-subtle", () => {
    const folder = createRef<HTMLInputElement>();
    const { rerender } = render(
      <DocumentFields view={makeView({ canRead: false })} folderInput={folder} />,
    );

    const before = screen.getByRole("button", { name: "Inspect documents" });
    expect(before).toBeDisabled();
    expect(before).toHaveAccessibleDescription(
      /\b(?:no (?:documents|files)(?: yet)?|(?:add|choose|upload|select)(?: at least)?(?: one| an?)?(?: issuer)? (?:documents?|files?)|(?:documents?|files?) (?:required|needed))\b/iu,
    );
    const beforeIcon = before.querySelector('svg[data-icon="leading"]');
    expect(beforeIcon).not.toBeNull();
    expect(beforeIcon).toHaveAttribute("aria-hidden", "true");
    expect(before).toHaveClass(
      "disabled:bg-surface-subtle",
      "disabled:text-text-disabled",
      "disabled:*:data-icon:text-text-disabled",
      "disabled:before:border-border-subtle",
    );
    expect(disallowedTokens(before)).toEqual([]);

    rerender(
      <DocumentFields
        view={makeView({
          canRead: true,
          documentRows: [{ name: "filing.txt", pendingCopy: false, copied: false }],
        })}
        folderInput={folder}
      />,
    );

    const after = screen.getByRole("button", { name: "Inspect documents" });
    expect(after).toBeEnabled();
    const afterIcon = after.querySelector('svg[data-icon="leading"]');
    expect(afterIcon).not.toBeNull();
    expect(afterIcon).toHaveAttribute("aria-hidden", "true");
    expect(after).toHaveClass(
      "bg-action-subtle",
      "hover:bg-action-subtle-hover",
      "text-pastel-blue-ink",
      "*:data-icon:text-pastel-blue-ink",
      "before:inset-0",
      "before:rounded-lg",
      "before:border",
      "before:border-success-edge",
      "before:pointer-events-none",
      "min-h-8",
      "px-3.5",
      "py-2.5",
    );
    expect(disallowedTokens(after)).toEqual([]);

    const busyView = makeView({ canRead: true, busy: "documents" });
    rerender(<DocumentFields view={busyView} folderInput={folder} />);
    const reading = screen.getByRole("button", { name: "Reading documents…" });
    expect(reading).toBeDisabled();
    expect(reading).toHaveClass("disabled:bg-surface-subtle", "disabled:text-text-disabled");
  });
});
