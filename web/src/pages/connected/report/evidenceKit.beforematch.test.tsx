import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Expanding } from "@/components/kit/Expanding";
import { Disclosure } from "./evidenceKit";

afterEach(cleanup);

function runRecord(open = false) {
  return (
    <Disclosure id="evidence-record-run" title="Show the run record" hint="Calls" open={open}>
      <Expanding summary="Recorded file hashes">
        <p>northbridge-filing.txt</p>
      </Expanding>
    </Disclosure>
  );
}

function triggerFor(summary: string) {
  const trigger = screen.getByText(summary).closest("button");
  if (!trigger) throw new Error(`Missing disclosure trigger for ${summary}`);
  return trigger;
}

function panelFor(trigger: HTMLButtonElement) {
  const panel = document.getElementById(trigger.getAttribute("aria-controls") ?? "");
  if (!panel) throw new Error(`Missing disclosure panel for ${trigger.textContent}`);
  return panel;
}

function beforeMatch(trigger: HTMLButtonElement) {
  fireEvent(panelFor(trigger), new Event("beforematch", { bubbles: true }));
}

function expectOpen(trigger: HTMLButtonElement) {
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(panelFor(trigger)).not.toHaveAttribute("hidden");
}

function expectClosed(trigger: HTMLButtonElement) {
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(panelFor(trigger)).toHaveAttribute("hidden", "until-found");
}

async function flushAnimationFrame() {
  await act(async () => {
    await new Promise<void>((resolve) => {
      requestAnimationFrame(() => {
        resolve();
      });
    });
  });
}

it("reveals closed file hashes without closing the open run record", () => {
  render(runRecord());
  const outer = triggerFor("Show the run record");
  const inner = triggerFor("Recorded file hashes");
  fireEvent.click(outer);
  expectOpen(outer);
  expectClosed(inner);

  beforeMatch(inner);

  expectOpen(inner);
  expectOpen(outer);
});

it("reveals both closed disclosures when find-in-page dispatches only on the inner panel", () => {
  render(runRecord());
  const outer = triggerFor("Show the run record");
  const inner = triggerFor("Recorded file hashes");
  expectClosed(outer);
  expectClosed(inner);

  // Check before act can flush queued updates. Chromium checks hidden as dispatch returns.
  act(() => {
    panelFor(inner).dispatchEvent(new Event("beforematch", { bubbles: true }));
    expectOpen(inner);
    expectOpen(outer);
  });
});

it("keeps both disclosures visible after a second beforematch on the outer panel", async () => {
  render(runRecord());
  const outer = triggerFor("Show the run record");
  const inner = triggerFor("Recorded file hashes");
  expectClosed(outer);
  expectClosed(inner);

  beforeMatch(inner);
  beforeMatch(outer);
  await flushAnimationFrame();

  expectOpen(inner);
  expectOpen(outer);
});

it("opens the run record for a beforematch on its own panel", () => {
  render(runRecord());
  const outer = triggerFor("Show the run record");
  const inner = triggerFor("Recorded file hashes");
  expectClosed(outer);
  expectClosed(inner);

  beforeMatch(outer);

  expectOpen(outer);
  expectClosed(inner);
});

it("keeps the run record visible after beforematch on its already-open panel", async () => {
  render(runRecord());
  const outer = triggerFor("Show the run record");
  fireEvent.click(outer);
  expectOpen(outer);

  beforeMatch(outer);
  await flushAnimationFrame();

  expectOpen(outer);
});

it("allows manual closing and a second nested reveal", () => {
  render(runRecord());
  const outer = triggerFor("Show the run record");
  const inner = triggerFor("Recorded file hashes");

  beforeMatch(inner);
  expectOpen(inner);
  expectOpen(outer);

  fireEvent.click(inner);
  expectClosed(inner);
  fireEvent.click(outer);
  expectClosed(outer);

  beforeMatch(inner);

  expectOpen(inner);
  expectOpen(outer);
});

it("resyncs the run record's open state while preserving its address anchor", () => {
  const { rerender } = render(runRecord());
  const anchor = document.getElementById("evidence-record-run");
  expect(anchor).toBeInTheDocument();
  expectClosed(triggerFor("Show the run record"));

  rerender(runRecord(true));

  const outer = triggerFor("Show the run record");
  const inner = triggerFor("Recorded file hashes");
  expectOpen(outer);
  expectClosed(inner);
  expect(document.getElementById("evidence-record-run")).toBe(anchor);
  beforeMatch(inner);
  expectOpen(inner);
  expectOpen(outer);

  rerender(runRecord());
  expectClosed(triggerFor("Show the run record"));
  expectClosed(triggerFor("Recorded file hashes"));
  expect(document.getElementById("evidence-record-run")).toBe(anchor);
});

it("keeps the nested panel and focus when the address flips open, and still follows it", () => {
  const { rerender } = render(runRecord(false));
  const outer = triggerFor("Show the run record");
  fireEvent.click(outer);
  const inner = triggerFor("Recorded file hashes");
  fireEvent.click(inner);
  inner.focus();
  expectOpen(inner);

  rerender(runRecord(true));

  expect(triggerFor("Recorded file hashes")).toBe(inner);
  expectOpen(inner);
  expect(document.activeElement).toBe(inner);
  expectOpen(triggerFor("Show the run record"));
});

it("opens and closes the block when the address flips, and keeps a hand toggle otherwise", () => {
  const { rerender } = render(runRecord(false));
  const outer = triggerFor("Show the run record");
  expectClosed(outer);
  rerender(runRecord(true));
  expectOpen(triggerFor("Show the run record"));
  rerender(runRecord(false));
  expectClosed(triggerFor("Show the run record"));

  fireEvent.click(triggerFor("Show the run record"));
  rerender(runRecord(false));
  expectOpen(triggerFor("Show the run record"));
});

it("opens a closed group around the block when find-in-page matches inside the block", () => {
  render(<Expanding summary="Audit records">{runRecord()}</Expanding>);
  const group = triggerFor("Audit records");
  const outer = triggerFor("Show the run record");
  const inner = triggerFor("Recorded file hashes");
  expectClosed(group);

  act(() => {
    panelFor(inner).dispatchEvent(new Event("beforematch", { bubbles: true }));
  });

  expectOpen(inner);
  expectOpen(outer);
  expectOpen(group);
});

it("keeps an open group open when find-in-page matches a closed block inside it", () => {
  render(
    <Expanding summary="Audit records" defaultOpen>
      {runRecord()}
    </Expanding>,
  );
  const group = triggerFor("Audit records");
  const outer = triggerFor("Show the run record");
  expectOpen(group);
  expectClosed(outer);

  act(() => {
    panelFor(outer).dispatchEvent(new Event("beforematch", { bubbles: true }));
  });

  expectOpen(outer);
  expectOpen(group);
});
