import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Stage badge legend roving tab stop", () => {
  it("keeps one tabbable trigger and moves it with arrows, Home and End", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(reply()))),
    );
    render(<ReportLibrary />);
    await screen.findByRole("rowheader", { name: /Allison Transmission/ });
    fireEvent.click(screen.getByRole("button", { name: "Status & schedule" }));
    const legend = screen.getByRole("group", { name: "Stage badge legend" });
    expect(legend).toHaveAccessibleDescription(/arrow keys/);
    const names = ["R Report", "F Forecast", "C Covenants", "M Market", "S Signal"];
    const triggers = () => names.map((name) => within(legend).getByRole("button", { name }));
    const tabbable = () => triggers().flatMap((el, i) => (el.tabIndex === 0 ? [i] : []));
    const press = (key: string) => {
      fireEvent.keyDown(document.activeElement as HTMLElement, { key });
    };
    expect(tabbable()).toEqual([0]);
    act(() => {
      triggers()[0]?.focus();
    });
    press("ArrowLeft");
    expect(triggers()[0]).toHaveFocus();
    press("ArrowRight");
    expect(triggers()[1]).toHaveFocus();
    expect(tabbable()).toEqual([1]);
    press("End");
    expect(triggers()[4]).toHaveFocus();
    expect(tabbable()).toEqual([4]);
    press("ArrowRight");
    expect(triggers()[4]).toHaveFocus();
    press("ArrowLeft");
    expect(triggers()[3]).toHaveFocus();
    press("Home");
    expect(triggers()[0]).toHaveFocus();
    expect(tabbable()).toEqual([0]);
  });
});
