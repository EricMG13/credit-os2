import { screen, waitFor, within } from "@testing-library/react";
import { sampleWith, serve, showLive } from "./test-helpers";

it("ends the initial Signal loading announcement when the live feed mounts", async () => {
  let deliver!: (response: Response) => void;
  const snapshot = new Promise<Response>((resolve) => {
    deliver = resolve;
  });
  const service = serve();
  service.replies.set("GET /signal/api/snapshot?format=2", () => snapshot);
  service.replies.set("GET /connected/signal-linked", () => Response.json({ linked: [] }));
  showLive();
  const stories = screen.getByRole("region", { name: "Stories", busy: true });
  expect(within(stories).getByText("Loading stories")).toBeInTheDocument();
  expect(screen.queryByRole("article")).toBeNull();

  deliver(Response.json(sampleWith()));
  await screen.findByRole("heading", {
    level: 2,
    name: "Corvane Packaging to close two plants as volumes fall",
  });
  expect(screen.queryByRole("region", { name: "Stories" })).toBeNull();
  const leaving = stories.closest('[data-motion="leaving"]');
  expect(leaving, "the initial skeleton remains mounted during the cross-fade").not.toBeNull();
  expect(stories).toBeInTheDocument();
  expect(leaving).toHaveAttribute("inert");
  expect(leaving).toHaveAttribute("aria-hidden", "true");

  await waitFor(() => expect(stories).not.toBeInTheDocument());
  expect(screen.queryByText("Loading stories")).toBeNull();
});
