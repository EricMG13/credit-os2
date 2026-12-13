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
  const { container } = showLive();
  const stories = screen.getByRole("region", { name: "Stories", busy: true });
  expect(within(stories).getByText("Loading stories")).toBeInTheDocument();
  expect(screen.queryByRole("article")).toBeNull();

  // Capture the first commit that shows the story or ends loading, before Motion removes the skeleton.
  let swap: unknown;
  const observer = new MutationObserver(() => {
    const heading = screen.queryByRole("heading", {
      level: 2,
      name: "Corvane Packaging to close two plants as volumes fall",
    });
    const accessibleStories = screen.queryByRole("region", { name: "Stories" });
    const loading = accessibleStories === stories && stories.getAttribute("aria-busy") === "true";
    if (heading === null && loading && within(stories).queryByText("Loading stories")) return;
    const leaving = stories.closest('[data-motion="leaving"]');
    swap = {
      headingMounted: heading !== null,
      storiesReachable: accessibleStories !== null,
      skeletonMounted: stories.isConnected,
      leaving: leaving !== null,
      inert: leaving?.hasAttribute("inert") ?? false,
      ariaHidden: leaving?.getAttribute("aria-hidden") ?? null,
    };
    observer.disconnect();
  });
  observer.observe(container, {
    childList: true,
    subtree: true,
    attributes: true,
    characterData: true,
  });
  try {
    deliver(Response.json(sampleWith()));
    await waitFor(() => {
      expect(swap, "the live feed leaves its loading state").toBeDefined();
    });
  } finally {
    observer.disconnect();
  }
  expect(swap, "the initial skeleton remains mounted during the cross-fade").toEqual({
    headingMounted: true,
    storiesReachable: false,
    skeletonMounted: true,
    leaving: true,
    inert: true,
    ariaHidden: "true",
  });

  await waitFor(() => expect(stories).not.toBeInTheDocument());
  expect(screen.queryByText("Loading stories")).toBeNull();
});
