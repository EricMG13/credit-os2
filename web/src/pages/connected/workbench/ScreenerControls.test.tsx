import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ScreenerControls } from "./ScreenerControls";

afterEach(cleanup);

it("uses singular issuer/instrument when totalCount is 1 and plural for 0 or >= 2", () => {
  const cases = [
    [0, "issuers", "0 issuers"],
    [1, "issuers", "1 issuer"],
    [2, "issuers", "2 issuers"],
    [0, "instruments", "0 instruments"],
    [1, "instruments", "1 instrument"],
    [3, "instruments", "3 instruments"],
  ] as const;

  for (const [totalCount, mode, expected] of cases) {
    render(
      <ScreenerControls
        totalCount={totalCount}
        mode={mode}
        activeIds={["issuer.name"]}
        onMode={vi.fn()}
        onToggleCol={vi.fn()}
      />,
    );
    expect(screen.getByText(expected)).toBeVisible();
    cleanup();
  }
});
