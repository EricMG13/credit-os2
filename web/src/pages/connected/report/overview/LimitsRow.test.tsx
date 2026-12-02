import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import type { GapReaderKind } from "../gapReader";
import { LimitationsLink } from "./LimitsRow";

const mocks = vi.hoisted(() => ({ rows: [] as { kind: GapReaderKind }[] }));
vi.mock("../gapReader", () => ({ readGaps: () => mocks.rows }));

const props = { run: {} as PublishedRun, view: {} as ReportView };

afterEach(() => {
  cleanup();
  mocks.rows = [];
});

it("draws one link to Evidence > What's missing, counting the reader's limitation rows only", () => {
  mocks.rows = [{ kind: "limitation" }, { kind: "register-gap" }, { kind: "limitation" }];
  render(<LimitationsLink {...props} />);
  expect(screen.getByRole("link", { name: "2 limitations" })).toHaveAttribute(
    "href",
    "#evidence/missing",
  );
});

it("says '1 limitation' for one", () => {
  mocks.rows = [{ kind: "limitation" }];
  render(<LimitationsLink {...props} />);
  expect(screen.getByRole("link", { name: "1 limitation" })).toBeInTheDocument();
});

it("draws nothing when the run has none: nothing collected is not a count of zero", () => {
  mocks.rows = [{ kind: "register-gap" }];
  const { container } = render(<LimitationsLink {...props} />);
  expect(container).toBeEmptyDOMElement();
});
