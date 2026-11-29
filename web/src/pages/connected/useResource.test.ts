import { createElement, useCallback } from "react";
import { act, cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { RequestError } from "./api";
import { asSentence, errorText, isUnreachable, useResource } from "./useResource";

afterEach(cleanup);

describe("errorText", () => {
  it("says the service cannot be reached for a fetch that never arrived, in any browser's words", () => {
    for (const message of [
      "Failed to fetch",
      "NetworkError when attempting to fetch resource.",
      "Load failed",
    ]) {
      const failure = new TypeError(message);
      expect(isUnreachable(failure)).toBe(true);
      expect(errorText(failure)).toBe(
        "The service cannot be reached. Try again, or ask whoever runs the service to check it.",
      );
    }
  });

  it("keeps the service's own message and any other error as written", () => {
    expect(errorText(new RequestError("unknown module CP-MODEL", 400))).toBe(
      "unknown module CP-MODEL",
    );
    expect(errorText(new Error("The published library could not be loaded."))).toBe(
      "The published library could not be loaded.",
    );
    // A TypeError from the page's own code is not a service that is down.
    const bug = new TypeError("Cannot read properties of undefined (reading 'x')");
    expect(isUnreachable(bug)).toBe(false);
    expect(errorText(bug)).toBe(bug.message);
    expect(errorText("boom")).toBe("The request failed. Try again.");
  });
});

describe("asSentence", () => {
  it("capitalises a service fragment and ends it with a full stop, once", () => {
    expect(asSentence("documents or answers changed after approval")).toBe(
      "Documents or answers changed after approval.",
    );
    expect(asSentence("Reload the page.")).toBe("Reload the page.");
    expect(asSentence(" unknown submission ")).toBe("Unknown submission.");
    expect(asSentence("")).toBe("");
  });
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useResource", () => {
  it("clears stale value, error, and unreachable immediately when load changes", async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const observed: ReturnType<typeof useResource<string>>[] = [];

    function Harness({ load }: { load: (signal: AbortSignal) => Promise<string> }) {
      const resource = useResource(load);
      observed.push(resource);
      return null;
    }

    const loadA = () => first.promise;
    const loadB = () => second.promise;

    const { rerender } = render(createElement(Harness, { load: loadA }));
    await act(async () => {
      first.resolve("A");
      await first.promise;
    });
    expect(observed.at(-1)?.value).toBe("A");

    observed.length = 0;
    rerender(createElement(Harness, { load: loadB }));
    expect(observed[0]).toMatchObject({
      value: undefined,
      error: "",
      unreachable: false,
    });

    await act(async () => {
      second.resolve("B");
      await second.promise;
    });
    expect(observed.at(-1)).toMatchObject({
      value: "B",
      error: "",
      unreachable: false,
    });
  });

  it("resets both unreachable and error immediately on retry and sets value on success", async () => {
    let attempt = 0;
    const first = deferred<string>();
    const second = deferred<string>();
    let latest!: ReturnType<typeof useResource<string>>;

    function Harness() {
      const load = useCallback(() => {
        attempt += 1;
        return attempt === 1 ? first.promise : second.promise;
      }, []);
      latest = useResource(load);
      return null;
    }

    render(createElement(Harness));
    await act(async () => {
      first.reject(new TypeError("Failed to fetch"));
      await first.promise.catch(() => undefined);
    });
    expect(latest.unreachable).toBe(true);
    expect(latest.error).not.toBe("");

    act(() => {
      latest.retry();
    });
    expect(latest.unreachable).toBe(false);
    expect(latest.error).toBe("");

    await act(async () => {
      second.resolve("recovered");
      await second.promise;
    });
    expect(latest).toMatchObject({
      value: "recovered",
      error: "",
      unreachable: false,
    });
  });

  it("does not expose old loadA state after rapid loadA -> loadB (pending) -> loadA switch", async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const third = deferred<string>();
    let callsA = 0;
    let latest!: ReturnType<typeof useResource<string>>;

    function Harness({ load }: { load: (signal: AbortSignal) => Promise<string> }) {
      latest = useResource(load);
      return null;
    }

    const loadA = () => {
      callsA += 1;
      return callsA === 1 ? first.promise : third.promise;
    };
    const loadB = () => second.promise;

    const { rerender } = render(createElement(Harness, { load: loadA }));
    await act(async () => {
      first.resolve("A1");
      await first.promise;
    });
    expect(latest.value).toBe("A1");

    rerender(createElement(Harness, { load: loadB }));
    expect(latest).toMatchObject({ value: undefined, error: "", unreachable: false });

    rerender(createElement(Harness, { load: loadA }));
    expect(latest).toMatchObject({ value: undefined, error: "", unreachable: false });

    await act(async () => {
      third.resolve("A2");
      await third.promise;
    });
    expect(latest).toMatchObject({ value: "A2", error: "", unreachable: false });
  });

  it("preserves previous value across load changes when keepPreviousValue is true while clearing error and unreachable", async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const third = deferred<string>();
    let latest!: ReturnType<typeof useResource<string>>;

    function Harness({ load }: { load: (signal: AbortSignal) => Promise<string> }) {
      latest = useResource(load, { keepPreviousValue: true });
      return null;
    }

    const loadA = () => first.promise;
    const loadB = () => second.promise;
    const loadC = () => third.promise;

    const { rerender } = render(createElement(Harness, { load: loadA }));
    await act(async () => {
      first.resolve("A");
      await first.promise;
    });
    expect(latest).toMatchObject({ value: "A", error: "", unreachable: false });

    rerender(createElement(Harness, { load: loadB }));
    expect(latest).toMatchObject({ value: "A", error: "", unreachable: false });

    await act(async () => {
      second.reject(new TypeError("Failed to fetch"));
      await second.promise.catch(() => undefined);
    });
    expect(latest.value).toBe("A");
    expect(latest.unreachable).toBe(true);
    expect(latest.error).not.toBe("");

    rerender(createElement(Harness, { load: loadC }));
    expect(latest).toMatchObject({ value: "A", error: "", unreachable: false });

    await act(async () => {
      third.resolve("C");
      await third.promise;
    });
    expect(latest).toMatchObject({ value: "C", error: "", unreachable: false });
  });
});
