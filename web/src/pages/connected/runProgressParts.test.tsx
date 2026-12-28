import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ResumedNotice } from "./runProgressParts";

afterEach(cleanup);

it("uses singular grammar when carrying over 1 accepted module and plural otherwise", () => {
  const { rerender } = render(
    <ResumedNotice resumedFrom="run-0" retainedModules={["CP-0"]} pathway="credit_snapshot" />,
  );
  expect(
    screen.getByText(
      "This run resumed from an earlier stopped run, carrying over 1 accepted module without re-running or re-paying for it.",
    ),
  ).toBeVisible();

  rerender(
    <ResumedNotice
      resumedFrom="run-0"
      retainedModules={["CP-0", "CP-1"]}
      pathway="credit_snapshot"
    />,
  );
  expect(
    screen.getByText(
      "This run resumed from an earlier stopped run, carrying over 2 accepted modules without re-running or re-paying for them.",
    ),
  ).toBeVisible();

  rerender(<ResumedNotice resumedFrom="run-0" retainedModules={[]} pathway="credit_snapshot" />);
  expect(
    screen.getByText(
      "This run resumed from an earlier stopped run without re-running or re-paying for already-accepted modules.",
    ),
  ).toBeVisible();
});

it("U20-07 states the carried-over count once and leaves the named modules to the pipeline", () => {
  render(
    <ResumedNotice
      resumedFrom="run-0"
      retainedModules={["CP-0", "CP-1"]}
      pathway="credit_snapshot"
    />,
  );
  expect(screen.getByText(/carrying over 2 accepted modules/u)).toBeVisible();
  expect(screen.getByRole("link", { name: "View earlier stopped run" })).toHaveAttribute(
    "href",
    "/run/run-0",
  );
  expect(screen.queryByRole("list", { name: "Carried-over modules" })).toBeNull();
});
