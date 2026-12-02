// Answer key S3-T4c, ruling G-17 (Clearance card, O-7 chips). Fixture: the G-16 register,
// leads/fixtures/cp5_g16_register.md, rendered as the CP-5 module page. Visible text and roles only.
import path from "node:path";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { fixtureEntry } from "./leads/markdown.fixture";
import { renderValidationPage } from "./leads/validation.fixture";

afterEach(cleanup);

const REGISTER = path.join(import.meta.dirname, "leads", "fixtures", "cp5_g16_register.md");

function clearance() {
  renderValidationPage(fixtureEntry("CP-5", REGISTER, { sha256: "a".repeat(64) }));
  return within(screen.getByRole("region", { name: "Clearance" }));
}

describe("G-17 Clearance card (G-16 fixture cp5_g16_register.md)", () => {
  it("G-17 status: the Clearance card shows the status 'Restricted' as a status chip", () => {
    expect(clearance().getAllByText("Restricted").length).toBeGreaterThanOrEqual(1);
  });

  it("G-17 chips (O-7): four count chips, always drawn: Critical 0, Material 1, Minor 1, Scope limit 0", () => {
    const card = clearance();
    for (const name of [/^Critical\s*0$/, /^Material\s*1$/, /^Minor\s*1$/, /^Scope limit\s*0$/]) {
      expect(card.getAllByRole("button", { name })).toHaveLength(1);
    }
  });

  it("G-17 pane: pressing 'Material 1' opens the pane on 'Acquisition financing terms are absent'", () => {
    fireEvent.click(clearance().getByRole("button", { name: /^Material\s*1$/ }));
    const pane = within(screen.getByRole("dialog"));
    expect(pane.getByText(/Acquisition financing terms are absent/)).toBeDefined();
    expect(pane.queryByText(/Hedge terms are summarised/)).toBeNull();
  });

  it.todo(
    "G-17 colours: Scope limit chip grey; Material amber; Minor grey; Critical red (browser)",
  );
});
