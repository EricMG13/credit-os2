import { fireEvent, render, screen } from "@testing-library/react";
import { ScopedSignalStrip } from "./ScopedSignalStrip";

type Groups = NonNullable<React.ComponentProps<typeof ScopedSignalStrip>["signalStories"]>;

const groups = (keys: string[]): Groups =>
  Object.fromEntries(
    keys.map((key) => [
      key,
      {
        name: `Issuer ${key}`,
        count7d: 1,
        stories: [{ id: `s-${key}`, headline: `Story ${key}`, date: "2026-12-01" }],
      },
    ]),
  );

const shownNames = (signalStories: Groups) => {
  const { unmount } = render(<ScopedSignalStrip signalState="ok" signalStories={signalStories} />);
  fireEvent.click(screen.getByRole("button", { name: "Show previews" }));
  const names = screen.getAllByRole("listitem").map((item) => item.textContent);
  unmount();
  return names;
};

it("draws the same six previews for same-date ties whatever order the issuers arrive in", () => {
  const keys = ["h", "c", "a", "g", "b", "f", "e", "d"];
  const forward = shownNames(groups(keys));
  const reversed = shownNames(groups([...keys].reverse()));
  expect(forward).toHaveLength(6);
  expect(reversed).toEqual(forward);
});

it("identifies out-of-date Signal stories and keeps the retained preview available", () => {
  render(<ScopedSignalStrip signalState="stale" signalStories={groups(["a"])} />);
  expect(screen.getByText("Signal stories may be out of date")).toBeVisible();
  expect(screen.getByText("1 story in 7 days")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Show previews" }));
  expect(screen.getByText("Story a")).toBeVisible();
  expect(screen.getByText("2026-12-01")).toBeVisible();
  expect(screen.getByRole("link", { name: "Issuer a" })).toHaveAttribute(
    "href",
    "/coverage?issuer=a",
  );
});
