import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { SignalSettingsIssuer } from "../slice";
import { IssuersSection } from "./IssuersSection";

const ISSUER = {
  id: "3",
  name: "Gamma Corp",
  aliases: [],
  cik: null,
  libraryKey: "(not linked)",
  source: null,
  aiMatch: null,
} satisfies SignalSettingsIssuer;

describe("IssuersSection", () => {
  it("never shows the service's unlinked marker as a Library key", () => {
    render(<IssuersSection issuers={[ISSUER]} filings={null} />);
    expect(screen.getByText("Unlinked by an Admin")).toBeVisible();
    expect(document.body.textContent).not.toContain("(not linked)");
  });
});
