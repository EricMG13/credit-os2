import { render, screen, waitFor, within } from "@testing-library/react";
import fixture from "../../../test-fixtures/signal-scenes.json";
import { SourceContext } from "../source";
import { SignalPage } from "./SignalPage";

function feed(id: "loading" | "main") {
  const scene = fixture.slice.scenes.find((item) => item.id === id);
  if (scene === undefined) throw new Error(`Missing Signal fixture scene: ${id}`);
  const signal = { ...fixture.slice, scenes: [{ ...scene, id: "main" }] };
  return (
    <SourceContext value={{ schema: "credit-os-data/1", issuers: [], signal }}>
      <SignalPage kind="feed" params={{ scene: "main", view: "for-you" }} />
    </SourceContext>
  );
}

it("ends the feed's loading announcement as the story list mounts, before the skeleton leaves", async () => {
  const { rerender } = render(feed("loading"));
  const stories = screen.getByRole("region", { name: "Stories", busy: true });
  expect(within(stories).getByText("Loading stories")).toBeInTheDocument();
  expect(screen.queryByRole("article")).toBeNull();

  rerender(feed("main"));
  expect(
    screen.getByRole("heading", {
      level: 2,
      name: "Corvane Packaging to close two plants as volumes fall",
    }),
  ).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Stories" })).toBeNull();
  const leaving = stories.closest('[data-motion="leaving"]');
  expect(leaving, "the feed skeleton remains mounted during the cross-fade").not.toBeNull();
  expect(stories).toBeInTheDocument();
  expect(leaving).toHaveAttribute("inert");
  expect(leaving).toHaveAttribute("aria-hidden", "true");

  await waitFor(() => expect(stories).not.toBeInTheDocument());
  expect(screen.queryByText("Loading stories")).toBeNull();
});
