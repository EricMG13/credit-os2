import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { vi } from "vitest";
import { envelope, mountWorkbench } from "./invariantFixture";

const acme = { key: "acme", name: "Acme", traceId: "issuer-acme" };
const peer = { key: "peer", name: "Peer" };
function mount() {
  mountWorkbench([acme, peer], {
    reply(path) {
      switch (path) {
        case "/connected/coverage/issuer/acme":
          return envelope(acme);
        case "/connected/coverage/issuer/peer":
          return envelope(peer);
        case "/connected/coverage/trace/issuer-acme":
          return envelope({
            formula: "Reported interest cover",
            totalOperands: 1,
            operands: [{ issuerKey: acme.key, value: "2.1" }],
          });
        default:
          throw new Error("Unexpected Coverage request: " + path);
      }
    },
  });
}

function press(button: HTMLElement) {
  act(() => {
    button.focus();
  });
  fireEvent.click(button);
}

/** Exercise React Aria's pending-animation path without emulating geometry in jsdom. */
function holdExit(dialog: HTMLElement) {
  const modal = dialog.parentElement;
  const overlay = modal?.parentElement;
  if (!modal || !overlay) throw new Error("Expected the Coverage modal and overlay");
  let finish!: () => void;
  const promise = new Promise<void>((resolve) => {
    finish = resolve;
  });
  for (const element of [modal, overlay]) {
    Object.defineProperty(element, "getAnimations", {
      value: () => [{ playState: "running", finished: promise }],
    });
  }
  return () =>
    act(() => {
      finish();
      return promise;
    });
}

async function open(issuer: string) {
  const opener = await screen.findByRole(
    "button",
    { name: "Open details for " + issuer },
    { timeout: 7000 },
  );
  press(opener);
  const inspector = screen.getByRole("dialog", { name: "Issuer inspector" });
  await within(inspector).findByRole("heading", { name: issuer });
  return { opener, inspector };
}

it("closes the nested trace independently and restores focus inside the inspector", async () => {
  mount();
  const { inspector } = await open("Acme");
  const trigger = within(inspector).getByRole("button", { name: "Trace for Key credit ratios" });
  press(trigger);
  const trace = screen.getByRole("dialog", { name: "Trace" });
  await within(trace).findByText("Reported interest cover");
  const finish = holdExit(trace);
  fireEvent.keyDown(trace, { key: "Escape" });
  expect(trace).toBeInTheDocument();
  expect(trace).toHaveTextContent("Reported interest cover");
  await finish();
  await waitFor(() => expect(trace).not.toBeInTheDocument());
  expect(screen.getByRole("dialog", { name: "Issuer inspector" })).toBe(inspector);
  await waitFor(() => expect(trigger).toHaveFocus());
});

it("keeps the inspector through exit and captures the new opener on reopening", async () => {
  mount();
  for (const issuer of ["Acme", "Peer"]) {
    const { opener, inspector } = await open(issuer);
    const focus = vi.spyOn(opener, "focus");
    const finish = holdExit(inspector);
    fireEvent.keyDown(inspector, { key: "Escape" });
    expect(inspector).toBeInTheDocument();
    expect(inspector).toHaveTextContent(issuer);
    await finish();
    await waitFor(() => expect(inspector).not.toBeInTheDocument());
    await waitFor(() => expect(opener).toHaveFocus());
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
  }
});

it("keeps the full report available ahead of the many-peer scroller", async () => {
  // Synthetic long list for desk example U13-I01.
  const others = Array.from({ length: 29 }, (_, i) => ({
    key: `peer-${String(i)}`,
    name: `Peer ${String(i)} Holdings International Limited`,
  }));
  const withReport = { ...acme, runFolder: "acme-report" };
  mountWorkbench([withReport, peer, ...others], {
    reply(path) {
      if (path === "/connected/coverage/issuer/acme") return envelope(withReport);
      if (path === "/connected/coverage/issuer/peer") return envelope(peer);
      throw new Error("Unexpected Coverage request: " + path);
    },
  });
  const { inspector } = await open("Acme");
  const drawer = within(inspector);
  const report = drawer.getByRole("link", { name: "Open full report →" });
  expect(report).toHaveAttribute("href", "/report/acme-report");
  expect(report.closest("footer")).toBeVisible();
  // The workbench retains 15 issuers, including the issuer displayed in the inspector.
  expect(drawer.getAllByRole("button", { name: /Peer/ })).toHaveLength(14);
  press(drawer.getByRole("button", { name: "Peer" }));
  expect(await drawer.findByRole("heading", { name: /^Peer$/ })).toBeVisible();
  expect(drawer.queryByRole("link", { name: "Open full report →" })).toBeNull();
});
