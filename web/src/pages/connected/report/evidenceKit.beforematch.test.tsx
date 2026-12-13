import { cleanup, fireEvent, render, screen } from "@testing-library/react";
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

function beforeMatch(trigger: HTMLButtonElement) {
  const panel = document.getElementById(trigger.getAttribute("aria-controls") ?? "");
  if (!panel) throw new Error(`Missing disclosure panel for ${trigger.textContent}`);
  fireEvent(panel, new Event("beforematch", { bubbles: true }));
}

it("reveals closed file hashes without closing the open run record", () => {
  render(runRecord());
  const outer = triggerFor("Show the run record");
  const inner = triggerFor("Recorded file hashes");
  fireEvent.click(outer);
  expect(outer).toHaveAttribute("aria-expanded", "true");
  expect(inner).toHaveAttribute("aria-expanded", "false");

  beforeMatch(inner);

  expect(inner).toHaveAttribute("aria-expanded", "true");
  expect(outer).toHaveAttribute("aria-expanded", "true");
});

it("reveals both closed disclosures when find-in-page reveals each hidden ancestor", () => {
  render(runRecord());
  const outer = triggerFor("Show the run record");
  const inner = triggerFor("Recorded file hashes");
  expect(outer).toHaveAttribute("aria-expanded", "false");
  expect(inner).toHaveAttribute("aria-expanded", "false");

  beforeMatch(inner);
  beforeMatch(outer);

  expect(inner).toHaveAttribute("aria-expanded", "true");
  expect(outer).toHaveAttribute("aria-expanded", "true");
});

it("opens the run record for a beforematch on its own panel", () => {
  render(runRecord());
  const outer = triggerFor("Show the run record");
  expect(outer).toHaveAttribute("aria-expanded", "false");

  beforeMatch(outer);

  expect(outer).toHaveAttribute("aria-expanded", "true");
  expect(triggerFor("Recorded file hashes")).toHaveAttribute("aria-expanded", "false");
});

it("resyncs the run record's open state while preserving its address anchor", () => {
  const { rerender } = render(runRecord());
  const anchor = document.getElementById("evidence-record-run");
  expect(anchor).toBeInTheDocument();
  expect(triggerFor("Show the run record")).toHaveAttribute("aria-expanded", "false");

  rerender(runRecord(true));

  const outer = triggerFor("Show the run record");
  expect(outer).toHaveAttribute("aria-expanded", "true");
  expect(document.getElementById("evidence-record-run")).toBe(anchor);
  beforeMatch(triggerFor("Recorded file hashes"));
  expect(outer).toHaveAttribute("aria-expanded", "true");

  rerender(runRecord());
  expect(triggerFor("Show the run record")).toHaveAttribute("aria-expanded", "false");
});
