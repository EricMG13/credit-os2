import { NO_FILTERS, type Filters } from "./model";
import { filtersOf, listScreens, recordOf, saveScreen, type ScreenRecord } from "./screens";

afterEach(() => {
  vi.unstubAllGlobals();
});

/** A response whose body can be seen being cancelled (Chromium holds the request open until it is). */
function answer(status: number) {
  const cancel = vi.fn(() => Promise.resolve());
  const response = {
    status,
    ok: status >= 200 && status < 300,
    body: { cancel },
    json: () => Promise.resolve({ screens: [] }),
  };
  vi.stubGlobal("fetch", () => Promise.resolve(response));
  return cancel;
}

describe("saved screens release the unread body (the page must reach network idle)", () => {
  it("cancels the body on 404 and offers none", async () => {
    const cancel = answer(404);
    expect(await listScreens(new AbortController().signal)).toBeNull();
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("cancels the body when the list fails", async () => {
    const cancel = answer(500);
    await expect(listScreens(new AbortController().signal)).rejects.toThrow("could not be loaded");
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("cancels the body when a save fails", async () => {
    const cancel = answer(500);
    await expect(saveScreen({ name: "n" } as Parameters<typeof saveScreen>[0])).rejects.toThrow(
      "could not be saved",
    );
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("does not cancel a body it reads", async () => {
    const cancel = answer(200);
    expect(await listScreens(new AbortController().signal)).toEqual([]);
    expect(cancel).not.toHaveBeenCalled();
  });
});

describe("S6-C9: the Sector chip's two lists in a saved record", () => {
  const view = (filters: Filters) => ({
    view: "grid" as const,
    periodGroup: null,
    columns: ["issuer"],
    sort: null,
    filters,
  });

  it("recordOf writes sectorL1 and sectorL2, and an untouched spread range", () => {
    const record = recordOf(
      "x",
      view({
        ...NO_FILTERS,
        sectorL1: ["Energy"],
        sectorL2: ["Oil"],
        ranges: { spread: { min: "1", max: "2" } },
      }),
    );
    expect(record.filters.sectorL1).toEqual(["Energy"]);
    expect(record.filters.sectorL2).toEqual(["Oil"]);
    expect(record.filters.ranges.spread).toEqual({ min: "1", max: "2" });
  });

  it("filtersOf reads a record stored before the change as two empty lists", () => {
    const stored = { id: "1", owner: "u", ...recordOf("old", view(NO_FILTERS)) };
    const before = { ...stored.filters };
    delete before.sectorL1;
    delete before.sectorL2;
    const read = filtersOf({ ...stored, filters: before }, "");
    expect(read.sectorL1).toEqual([]);
    expect(read.sectorL2).toEqual([]);
  });
});
