// A topic order is looked up by its own key: a channel topic named like an Object.prototype member
// whose order is missing must raise the wiring-fault error, not read an inherited value.
import { render, screen } from "@testing-library/react";
import fixture from "../../../test-fixtures/signal-scenes.json";
import { SourceContext } from "../source";
import { SignalPage } from "./SignalPage";
import type * as SliceModule from "./slice";
import { readSlice, type SignalSlice } from "./slice";
import { show } from "./test-helpers";

const actual = await vi.importActual<typeof SliceModule>("./slice");
vi.mock("./slice", async (importOriginal) => {
  const real = await importOriginal<typeof SliceModule>();
  return { ...real, readSlice: vi.fn(real.readSlice) };
});

/** The fixture's main scene with channel topic "constructor" and an ordinary-object order list lacking it. */
function withoutOrder(): SignalSlice {
  const read = actual.readSlice(fixture.slice);
  if (read.kind !== "ok") throw new Error("the fixture reads");
  const copy = structuredClone(read.data);
  const { feed, channels } = copy.scenes[0].snapshot;
  channels.topics[0] = {
    id: "constructor",
    name: "Constructor",
    count: null,
    followed: false,
    keywords: [],
  };
  feed.topics = {};
  return copy;
}

afterEach(() => {
  window.location.hash = "";
  vi.spyOn(console, "error").mockRestore();
  vi.mocked(readSlice).mockReset().mockImplementation(actual.readSlice);
});

describe("the topic page's order lookup", () => {
  it("throws the wiring-fault error when a topic has no order of its own", () => {
    vi.mocked(readSlice).mockReturnValue({ kind: "ok", data: withoutOrder() });
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    expect(() => show("/signal/main/topic/constructor", fixture.slice)).toThrow(
      'the slice reader let through topic "constructor" with no order',
    );
  });
});

describe("SignalPage slice memoization", () => {
  it("does not re-run readSlice when rerendered with the same signal reference", () => {
    const source = {
      schema: "credit-os-data/1" as const,
      issuers: [],
      signal: fixture.slice,
    };
    const { rerender } = render(
      <SourceContext.Provider value={source}>
        <SignalPage kind="feed" params={{ scene: "main", view: "for-you" }} />
      </SourceContext.Provider>,
    );
    expect(screen.getByRole("heading", { level: 1, name: "For you" })).toBeVisible();
    expect(vi.mocked(readSlice)).toHaveBeenCalledTimes(1);

    rerender(
      <SourceContext.Provider value={{ ...source }}>
        <SignalPage kind="feed" params={{ scene: "main", view: "latest" }} />
      </SourceContext.Provider>,
    );
    expect(screen.getByRole("heading", { level: 1, name: "Latest" })).toBeVisible();
    expect(vi.mocked(readSlice)).toHaveBeenCalledTimes(1);
  });
});
