import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Composer } from "./Composer";

afterEach(cleanup);

const FORBIDDEN = /stage|idea|issuer|publish|view[- ]first|plan|evidence|chain|draft/i;

describe("Composer (1a-1, D1200, U-1)", () => {
  it("1a-1 offers a question and shortcuts without workflow controls", () => {
    const onSend = vi.fn<(text: string) => void>();
    render(<Composer running={false} onSend={onSend} />);
    const textbox = screen.getByRole("textbox", { name: "Question" });
    const send = screen.getByRole("button", { name: "Send" });
    expect(textbox).toBeVisible();
    expect(send).toBeEnabled();
    expect(screen.getByRole("button", { name: "Skills" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Topics" })).toBeVisible();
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

  it("inserts a trigger at the caret and opens attachments by click or drop", () => {
    const onDropFile = vi.fn<(file: File) => void>();
    const onOpenAttach = vi.fn<() => void>();
    const onCursorChange = vi.fn<(position: number) => void>();
    const props = { running: false, onSend: vi.fn(), onOpenAttach, onDropFile, onCursorChange };
    const { rerender } = render(<Composer {...props} />);
    const box = screen.getByRole("textbox");
    if (!(box instanceof HTMLTextAreaElement)) throw new Error("Expected a textarea");
    fireEvent.change(box, { target: { value: "Compare on leverage" } });
    box.setSelectionRange(8, 8);
    fireEvent.click(box);
    fireEvent.click(screen.getByRole("button", { name: "Topics" }));
    expect(box).toHaveFocus();
    expect(box).toHaveValue("Compare @ on leverage");
    expect(box.selectionStart).toBe(9);
    expect(onCursorChange).toHaveBeenLastCalledWith(9);
    const attach = screen.getByRole("button", { name: "Attach file" });
    fireEvent.click(attach);
    expect(onOpenAttach).toHaveBeenCalledOnce();
    const file = new File(["notes"], "notes.txt");
    fireEvent.drop(box, { dataTransfer: { files: [file], types: ["Files"] } });
    expect(onDropFile).toHaveBeenCalledExactlyOnceWith(file);
    const attachment = { onClose: vi.fn(), onAttached: vi.fn(), sessionId: "chat", rev: 1 };
    rerender(<Composer {...props} attachment={attachment} />);
    expect(attach).toHaveAttribute("aria-expanded", "true");
    const heading = screen.getByRole("heading", { name: "Add a file" });
    expect(heading).toHaveFocus();
    fireEvent.keyDown(heading, { key: "Escape" });
    expect(attachment.onClose).toHaveBeenCalledOnce();
    expect(attach).toHaveFocus();
  });

  it("queues text only when no skill is picked and exposes mode only for picked skills", () => {
    const onQueue = vi.fn<(text: string) => void>();
    const onModeChange = vi.fn();
    const props = { onSend: vi.fn(), onQueue, onModeChange };
    const { rerender } = render(<Composer {...props} running mode="auto" />);
    const queue = screen.getByRole("button", { name: "Queue" });
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: " Check maturities " } });
    fireEvent.click(queue);
    expect(onQueue).toHaveBeenCalledExactlyOnceWith("Check maturities");
    expect(box).toHaveValue("");
    rerender(<Composer {...props} running value="Follow-up" pickedSkillCount={1} mode="auto" />);
    expect(queue).toBeDisabled();
    expect(queue).toHaveAccessibleDescription("Remove skills to queue a follow-up");
    rerender(<Composer {...props} running={false} pickedSkillCount={1} mode="auto" />);
    fireEvent.change(screen.getByRole("combobox", { name: "Chain mode" }), {
      target: { value: "guided" },
    });
    expect(onModeChange).toHaveBeenCalledExactlyOnceWith("guided");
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
