import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AccountControl } from "./AccountControl";

const reader = { id: 1, display_name: "Ada Analyst", profile_type: "reader" };

function response(account: typeof reader | null, status = 200) {
  return Response.json({ account }, { status });
}

function requestPath(input: RequestInfo | URL) {
  if (typeof input === "string") return input;
  if (input instanceof URL) return input.pathname;
  return input.url;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("AccountControl", () => {
  it("reads the actual Reader and signs out without changing their profile", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const path = requestPath(input);
      if (path === "/auth/me") return Promise.resolve(response(reader));
      if (path === "/auth/sign-out" && init?.method === "POST")
        return Promise.resolve(new Response(null, { status: 204 }));
      throw new Error(`Unexpected request ${path}`);
    });
    const navigate = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    render(<AccountControl navigate={navigate} />);
    const trigger = await screen.findByRole("button", { name: /Ada Analyst.*Reader/ });
    expect(trigger).toHaveClass("outline-focus-ring");
    fireEvent.click(trigger);
    expect(screen.getByText("Reader profile")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Admin console" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith("/sign-in");
    });
    expect(
      fetchMock.mock.calls.map(([path, init]) => [requestPath(path), init?.method ?? "GET"]),
    ).toEqual([
      ["/auth/me", "GET"],
      ["/auth/sign-out", "POST"],
    ]);
  });

  it("shows a fixed sign-out failure without rendering the server response or redirecting", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL): Promise<Response> => {
      if (requestPath(input) === "/auth/me") return Promise.resolve(response(reader));
      return Promise.resolve(Response.json({ error: "private route detail" }, { status: 503 }));
    });
    const navigate = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<AccountControl navigate={navigate} />);
    fireEvent.click(await screen.findByRole("button", { name: /Ada Analyst.*Reader/ }));
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "You could not be signed out. Try again.",
    );
    expect(document.body.textContent).not.toContain("private route detail");
    expect(navigate).not.toHaveBeenCalled();
  });

  it("renders no account control and makes no auth request when sign-in is disabled", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<AccountControl enabled={false} navigate={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows local work-PC mode without passcode form or Sign out when account.local is true", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL): Promise<Response> => {
      if (requestPath(input) === "/auth/me") {
        return Promise.resolve(
          Response.json({
            account: { id: 1, display_name: "Eric Green", profile_type: "admin", local: true },
          }),
        );
      }
      throw new Error(`Unexpected request ${requestPath(input)}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<AccountControl navigate={vi.fn()} />);

    const trigger = await screen.findByRole("button", { name: "Eric Green · Admin" });
    fireEvent.click(trigger);
    expect(screen.getByText("Eric Green")).toBeInTheDocument();
    expect(screen.getByText("Admin profile · Local work-PC mode")).toBeInTheDocument();
    expect(screen.queryByLabelText("Access passcode")).toBeNull();
    expect(screen.queryByRole("button", { name: "Use passcode" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
  });

  it("aborts the /auth/me request on unmount and ignores late settle", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => undefined);
    for (const outcome of ["resolve", "reject"] as const) {
      const signals: (AbortSignal | null | undefined)[] = [];
      const pending: {
        resolve: ((value: Response) => void) | undefined;
        reject: ((reason?: unknown) => void) | undefined;
      } = { resolve: undefined, reject: undefined };
      const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        if (requestPath(input) === "/auth/me") {
          signals.push(init?.signal);
          return new Promise<Response>((resolve, reject) => {
            pending.resolve = resolve;
            pending.reject = reject;
          });
        }
        throw new Error(`Unexpected request ${requestPath(input)}`);
      });
      vi.stubGlobal("fetch", fetchMock);

      const { unmount } = render(<AccountControl navigate={vi.fn()} />);
      expect(fetchMock).toHaveBeenCalledTimes(1);
      const signal = signals[0];
      expect(signal).toBeInstanceOf(AbortSignal);
      expect(signal?.aborted).toBe(false);

      unmount();
      expect(signal?.aborted).toBe(true);

      await act(async () => {
        if (outcome === "resolve") pending.resolve?.(response(reader));
        else pending.reject?.(new DOMException("Aborted", "AbortError"));
        await new Promise<void>((resolve) => {
          setTimeout(resolve, 0);
        });
      });
    }
    expect(consoleError).not.toHaveBeenCalled();
  });
});
