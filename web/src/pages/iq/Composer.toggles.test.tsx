import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Composer } from "./Composer";

afterEach(cleanup);

const FORBIDDEN = /stage|idea|issuer|publish|view[- ]first|plan|evidence|chain|draft/i;

describe("Composer search options", () => {
  it.each([
    [true, false, false],
    [true, true, false],
    [false, false, false],
    [false, true, true],
  ] as const)("shows Credit OS %s and Web search %s", (cosEnabled, webEnabled, generalChat) => {
    const onCosToggle = vi.fn<(enabled: boolean) => void>();
    const onWebToggle = vi.fn<(enabled: boolean) => void>();
    const onSend = vi.fn<(text: string) => void>();
    render(
      <Composer
        running={false}
        value="Check maturities"
        onSend={onSend}
        cosEnabled={cosEnabled}
        onCosToggle={onCosToggle}
        webEnabled={webEnabled}
        onWebToggle={onWebToggle}
      />,
    );

    const creditOs = screen.getByRole("button", { name: "Credit OS" });
    const web = screen.getByRole("button", { name: "Web search" });
    expect(creditOs).toHaveAttribute("aria-pressed", String(cosEnabled));
    expect(web).toHaveAttribute("aria-pressed", String(webEnabled));
    expect(Boolean(screen.queryByText("General chat mode"))).toBe(generalChat);

    fireEvent.click(creditOs);
    fireEvent.click(web);
    expect(onCosToggle).toHaveBeenCalledExactlyOnceWith(!cosEnabled);
    expect(onWebToggle).toHaveBeenCalledExactlyOnceWith(!webEnabled);
    expect(onSend).not.toHaveBeenCalled();
  });

  it.each([
    [undefined, "Private — web locked"],
    [null, "Private — web locked"],
    ["  Scan pending — web locked  ", "Scan pending — web locked"],
    ["Scan explanation pending", "Scan explanation pending"],
    ["Draft attachment locks web search", "Web search locked"],
    ["  ", "Private — web locked"],
  ] as const)("blocks Web search with lock reason %s", (webLockReason, message) => {
    const onWebToggle = vi.fn<(enabled: boolean) => void>();
    const props = {
      running: false,
      onSend: vi.fn(),
      cosEnabled: false,
      webEnabled: true,
      onWebToggle,
    };
    const { rerender } = render(<Composer {...props} />);
    const web = screen.getByRole("button", { name: "Web search" });
    expect(web).toHaveAttribute("aria-pressed", "true");

    rerender(<Composer {...props} webLocked webLockReason={webLockReason} />);
    expect(web).toBeDisabled();
    expect(web).toHaveAttribute("aria-pressed", "false");
    expect(web).toHaveAccessibleDescription(message);
    const lock = screen.getByText(message);
    expect(lock).toBeVisible();
    expect(lock).toHaveAttribute("title", message);
    expect(screen.queryByText("General chat mode")).toBeNull();

    fireEvent.click(web);
    fireEvent.keyDown(web, { key: "Enter", code: "Enter" });
    fireEvent.keyUp(web, { key: "Enter", code: "Enter" });
    expect(onWebToggle).not.toHaveBeenCalled();
  });

  it("uses Space and Enter on the focused toggles", () => {
    const onCosToggle = vi.fn<(enabled: boolean) => void>();
    const onWebToggle = vi.fn<(enabled: boolean) => void>();
    const onSend = vi.fn<(text: string) => void>();
    render(
      <Composer
        running={false}
        onSend={onSend}
        onCosToggle={onCosToggle}
        onWebToggle={onWebToggle}
      />,
    );
    const creditOs = screen.getByRole("button", { name: "Credit OS" });
    const web = screen.getByRole("button", { name: "Web search" });
    expect(creditOs).toHaveAttribute("aria-pressed", "true");
    expect(web).toHaveAttribute("aria-pressed", "false");

    for (const [button, key, code] of [
      [creditOs, " ", "Space"],
      [web, "Enter", "Enter"],
    ] as const) {
      act(() => {
        button.focus();
      });
      expect(button).toHaveFocus();
      fireEvent.keyDown(button, { key, code });
      fireEvent.keyUp(button, { key, code });
    }
    expect(onCosToggle).toHaveBeenCalledExactlyOnceWith(false);
    expect(onWebToggle).toHaveBeenCalledExactlyOnceWith(true);
    expect(onSend).not.toHaveBeenCalled();
  });

  it("reflects the supplied queue count and omits options for the legacy caller", () => {
    const props = {
      running: false,
      onSend: vi.fn(),
      pickedSkillCount: 1,
      mode: "auto" as const,
      onModeChange: vi.fn(),
    };
    const { rerender } = render(<Composer {...props} queuedCount={2} />);
    const queued = screen.getByRole("status");
    expect(queued).toBeVisible();
    expect(queued).toHaveTextContent("2 queued");
    expect(queued).not.toHaveAttribute("aria-label");
    expect(screen.getByRole("combobox", { name: "Chain mode" })).toBeVisible();
    rerender(<Composer {...props} />);
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByRole("group", { name: "Search options" })).toBeNull();
  });

  it("keeps every control name in the opted-in composer free of workflow words", () => {
    render(
      <Composer
        running={false}
        onSend={vi.fn()}
        pickedSkillCount={1}
        mode="auto"
        onModeChange={vi.fn()}
        onOpenAttach={vi.fn()}
        webLocked
        queuedCount={2}
      />,
    );
    expect(screen.getByRole("combobox", { name: "Skill mode" })).toBeVisible();
    const roles = ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const;
    for (const role of roles) {
      for (const control of screen.queryAllByRole(role)) {
        expect(control).not.toHaveAccessibleName(FORBIDDEN);
      }
    }
  });
});
