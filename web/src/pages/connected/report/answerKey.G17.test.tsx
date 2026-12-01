// Answer key S3-T4a, ruling G-17 (Clearance card). The G-16 fixture
// web/src/pages/connected/report/leads/fixtures/cp5_g16_register.md is not on this base, so the
// key lines wait as todos for the controller to port once it lands.
import { describe, it } from "vitest";

describe("G-17 Clearance card (G-16 fixture cp5_g16_register.md, not on this base)", () => {
  it.todo('G-17 status: the card shows a "Restricted" status');
  it.todo('G-17 chips: buttons read "Critical 0", "Material 1", "Minor 1"');
  it.todo(
    'G-17 pane: pressing "Material 1" opens the pane on "Acquisition financing terms are absent"',
  );
});
