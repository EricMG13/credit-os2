import { listScreens, saveScreen } from "./screens";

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
    await expect(
      saveScreen({ name: "n" } as Parameters<typeof saveScreen>[0]),
    ).rejects.toThrow("could not be saved");
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("does not cancel a body it reads", async () => {
    const cancel = answer(200);
    expect(await listScreens(new AbortController().signal)).toEqual([]);
    expect(cancel).not.toHaveBeenCalled();
  });
});
