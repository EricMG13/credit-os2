import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Composer } from "./Composer";

afterEach(cleanup);

const FORBIDDEN = /stage|idea|issuer|publish|view first/i;

describe("Composer (1a-1, D1200, U-1)", () => {
  it("1a-1 draws only a textbox and Send with none of the five forbidden controls", () => {
    const onSend = vi.fn<(text: string) => void>();
    render(<Composer running={false} onSend={onSend} />);
    const textbox = screen.getByRole("textbox");
    const send = screen.getByRole("button", { name: "Send" });
    expect(textbox).toBeVisible();
    expect(send).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
    const roles = ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const;
    for (const role of roles) {
      for (const el of screen.queryAllByRole(role)) {
        expect(el).not.toHaveAccessibleName(FORBIDDEN);
      }
    }
    fireEvent.change(textbox, { target: { value: "   " } });
    fireEvent.click(send);
    expect(onSend).not.toHaveBeenCalled();
    fireEvent.change(textbox, { target: { value: "What is a covenant?" } });
    fireEvent.click(send);
    expect(onSend).toHaveBeenCalledExactlyOnceWith("What is a covenant?");
  });

  it("D1200 / U-1 disables Send with running notice and keeps it disabled until terminal", () => {
    const onSend = vi.fn<(text: string) => void>();
    const onStop = vi.fn<() => void>();
    const { rerender } = render(
      <Composer running stopping={false} onSend={onSend} onStop={onStop} />,
    );
    const send = screen.getByRole("button", { name: "Send" });
    const stop = screen.getByRole("button", { name: "Stop" });
    expect(send).toBeDisabled();
    expect(stop).toBeEnabled();
    expect(screen.getByText("An answer is running. Stop it to send another.")).toBeVisible();
    fireEvent.click(stop);
    expect(onStop).toHaveBeenCalledOnce();
    rerender(<Composer running={false} stopping onSend={onSend} onStop={onStop} />);
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(screen.getByText("An answer is running. Stop it to send another.")).toBeVisible();
    rerender(<Composer running={false} stopping={false} onSend={onSend} onStop={onStop} />);
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
    expect(screen.queryByText("An answer is running. Stop it to send another.")).toBeNull();
  });
});
