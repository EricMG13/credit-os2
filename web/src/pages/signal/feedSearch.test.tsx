import { fireEvent, screen } from "@testing-library/react";
import { currentWith, serve, showLive } from "./live/test-helpers";

// SIGNAL-Q-012: local search requires every whitespace-split term in any order,
// matching the server's _search_match.
it("unfiltered search matches every term in any order", async () => {
  serve(currentWith());
  showLive("#/signal/main/feed/for-you");
  const box = await screen.findByPlaceholderText("Search stories");
  for (const value of ["Corvane close", "close Corvane", "  CLOSE   corvane "]) {
    fireEvent.change(box, { target: { value } });
    expect(screen.queryAllByText(/Corvane Packaging to close/).length).toBeGreaterThan(0);
  }
  fireEvent.change(box, { target: { value: "Corvane zzzmissing" } });
  expect(screen.queryAllByText(/Corvane Packaging to close/)).toHaveLength(0);
});
