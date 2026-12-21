import { useState } from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Failure } from "./api";
import { IssuerPicker, type PickerIssuer } from "./IssuerPicker";
import {
  installIqTestCleanup,
  jsonReply,
  makeDeferred,
  mockFetch,
  pendingResponse,
  urlOf,
} from "./iqTestHelpers";

function openPickerChat(opts: {
  pickerUrl?: string;
  onPicker: (url: string) => Promise<Response>;
  onSessionError?: (f: Failure) => void;
  initialInput?: string;
}) {
  mockFetch((input) => {
    const u = urlOf(input);
    const hit = opts.pickerUrl ? u === opts.pickerUrl : u.startsWith("/connected/iq/picker");
    return hit ? opts.onPicker(u) : pendingResponse();
  });
  function Harness() {
    const [text, setText] = useState(opts.initialInput ?? "");
    const [picked, setPicked] = useState<readonly PickerIssuer[]>([]);
    return (
      <>
        <input
          aria-label="Draft"
          value={text}
          onChange={(e) => {
            setText(e.currentTarget.value);
          }}
        />
        <IssuerPicker
          text={text}
          picked={picked}
          onPick={(i, s, e) => {
            setPicked((p) => (p.some((x) => x.key === i.key) ? p : [...p, i]));
            setText((p) => p.slice(0, s) + p.slice(e));
          }}
          onRemove={(k) => {
            setPicked((p) => p.filter((x) => x.key !== k));
          }}
          onSessionError={opts.onSessionError}
        />
      </>
    );
  }
  render(<Harness />);
  return Promise.resolve(screen.getByLabelText("Draft"));
}

installIqTestCleanup();

describe("IssuerPicker (PD-1a-29, 1a-7, PD-27-11)", () => {
  it("draws no issuer list and makes zero picker fetches before @ is typed", async () => {
    const pickerUrls: string[] = [];
    const textbox = await openPickerChat({
      onPicker: (url) => {
        pickerUrls.push(url);
        return jsonReply({ issuers: [{ key: "XP", name: "Example P", asOf: "2026-09-30" }] });
      },
    });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(screen.queryByText(/issuer/i)).toBeNull();
    fireEvent.change(textbox, { target: { value: "What is leverage?" } });
    fireEvent.change(textbox, { target: { value: "Contact email@example.com" } });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(pickerUrls).toEqual([]);
  });

  it("fetches matching issuers on @Ex, deduplicates chips, and removes picked chips", async () => {
    const queries: string[] = [];
    const textbox = await openPickerChat({
      onPicker: (url) => {
        queries.push(url);
        return jsonReply({
          issuers: [
            { key: "XP", name: "Example P", asOf: "2026-09-30" },
            { key: "XQ", name: "Example Q", asOf: "2026-10-15" },
          ],
        });
      },
      initialInput: "Compare @Ex",
    });
    const listbox = await screen.findByRole("listbox");
    expect(queries).toEqual(["/connected/iq/picker?q=Ex"]);
    expect(within(listbox).getByText("Example P")).toBeVisible();
    expect(within(listbox).getByText("2026-09-30")).toBeVisible();

    fireEvent.click(within(listbox).getByRole("option", { name: /Example P/ }));
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(textbox).toHaveValue("Compare ");
    expect(screen.getByRole("button", { name: "Remove Example P" })).toBeVisible();

    fireEvent.change(textbox, { target: { value: "Compare @Ex" } });
    fireEvent.click(within(await screen.findByRole("listbox")).getByRole("option", { name: /P/ }));
    expect(screen.getAllByRole("button", { name: "Remove Example P" })).toHaveLength(1);

    fireEvent.change(textbox, { target: { value: "Compare @Ex" } });
    fireEvent.click(within(await screen.findByRole("listbox")).getByRole("option", { name: /Q/ }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Example P" }));
    expect(screen.queryByRole("button", { name: "Remove Example P" })).toBeNull();
    expect(screen.getByRole("button", { name: "Remove Example Q" })).toBeVisible();
  });

  it("ignores stale out-of-order picker responses when query changes", async () => {
    const first = makeDeferred();
    const second = makeDeferred();
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/picker?q=E") return first.promise;
      if (url === "/connected/iq/picker?q=Ex") return second.promise;
      return pendingResponse();
    });
    const noop = () => undefined;
    const { rerender } = render(
      <IssuerPicker text="@E" picked={[]} onPick={noop} onRemove={noop} />,
    );
    rerender(<IssuerPicker text="@Ex" picked={[]} onPick={noop} onRemove={noop} />);
    second.resolve(
      Response.json({ issuers: [{ key: "XQ", name: "Example Q", asOf: "2026-09-30" }] }),
    );
    expect(await screen.findByRole("option", { name: /Example Q/ })).toBeVisible();
    first.resolve(
      Response.json({ issuers: [{ key: "OLD", name: "Stale Corp", asOf: "2025-01-01" }] }),
    );
    await act(async () => {
      await first.promise;
      await new Promise<void>((resolve) => {
        setTimeout(resolve, 0);
      });
    });
    expect(screen.queryByText("Stale Corp")).toBeNull();
    expect(screen.getByRole("option", { name: /Example Q/ })).toBeVisible();
  });

  it("draws failure.message in an alert on 409 library_unavailable without crashing", async () => {
    const message = "The library cannot be read right now.";
    const textbox = await openPickerChat({
      pickerUrl: "/connected/iq/picker?q=Ex",
      onPicker: () => jsonReply({ error: "library_unavailable", message }, 409),
      initialInput: "@Ex",
    });
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(message)).toBeVisible();
    expect(screen.queryByRole("heading", { level: 1, name: "Page not found" })).toBeNull();
    expect(textbox).toBeVisible();
  });

  it("routes 409 iq_unavailable via onSessionError and hides listbox when disabled", async () => {
    const onSessionError = vi.fn<(failure: Failure) => void>();
    await openPickerChat({
      pickerUrl: "/connected/iq/picker?q=Ex",
      onPicker: () => jsonReply({ error: "iq_unavailable", message: "IQ off" }, 409),
      onSessionError,
      initialInput: "@Ex",
    });
    await waitFor(() => {
      expect(onSessionError).toHaveBeenCalledWith(
        expect.objectContaining({ status: 409, error: "iq_unavailable" }),
      );
    });
    const noop = () => undefined;
    const xq = [{ key: "XQ", name: "Example Q", asOf: "2026-10-15" }];
    render(<IssuerPicker text="Draft @Ex" picked={xq} disabled onPick={noop} onRemove={noop} />);
    expect(screen.getByRole("button", { name: "Remove Example Q" })).toBeDisabled();
    expect(screen.queryByRole("listbox")).toBeNull();
  });
});
