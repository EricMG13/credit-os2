// A topic order is looked up by its own key: a channel topic named like an Object.prototype member
// whose order is missing must raise the wiring-fault error, not read an inherited value.
import fixture from "../../../test-fixtures/signal-scenes.json";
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

describe("the topic page's order lookup", () => {
  afterEach(() => {
    window.location.hash = "";
    vi.spyOn(console, "error").mockRestore();
  });

  it("throws the wiring-fault error when a topic has no order of its own", () => {
    vi.mocked(readSlice).mockReturnValue({ kind: "ok", data: withoutOrder() });
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    expect(() => show("/signal/main/topic/constructor", fixture.slice)).toThrow(
      'the slice reader let through topic "constructor" with no order',
    );
  });
});
