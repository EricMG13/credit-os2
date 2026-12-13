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
  expect([...container.querySelectorAll("h1")].map((node) => node.textContent)).toEqual(["Signal"]);
  expect(screen.queryByRole("article")).toBeNull();

  // Capture the first commit that shows the story or ends loading.
  let swap: unknown;
  const observer = new MutationObserver(() => {
    const heading = screen.queryByRole("heading", {
      level: 2,
      name: "Corvane Packaging to close two plants as volumes fall",
    });
    const accessibleStories = screen.queryByRole("region", { name: "Stories" });
    const loading = accessibleStories === stories && stories.getAttribute("aria-busy") === "true";
    if (heading === null && loading && within(stories).queryByText("Loading stories")) return;
    swap = {
      headingMounted: heading !== null,
      storiesReachable: accessibleStories !== null,
      skeletonMounted: stories.isConnected,
      leaving: container.querySelector('[data-motion="leaving"]') !== null,
      pageHeadings: [...container.querySelectorAll("h1")].map((node) => node.textContent),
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
  expect(swap, "the first snapshot replaces the page skeleton in the same commit").toEqual({
    headingMounted: true,
    storiesReachable: false,
    skeletonMounted: false,
    leaving: false,
    pageHeadings: ["For you"],
  });

  expect(screen.queryByText("Loading stories")).toBeNull();
});
