import { act, fireEvent, render, screen } from "@testing-library/react";
import { memo, useEffect, useState } from "react";
import { CopyProvider, useCopy } from "./CopyToast";

function Copier() {
  const copy = useCopy();
  return (
    <button
      type="button"
      onClick={() => {
        void copy("x", "The value");
      }}
    >
      Copy
    </button>
  );
}

describe("the copy toast", () => {
  it("clears the mobile bar below 768px and leaves both side gutters (S4-017)", async () => {
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: () => Promise.resolve() },
      configurable: true,
    });
    render(
      <CopyProvider>
        <Copier />
      </CopyProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    const toast = await screen.findByRole("status");
    // The bar under 768px is 4rem (h-16) tall: the toast sits above it, inside the 1rem gutters.
    expect(toast).toHaveClass("bottom-20", "left-4", "right-4");
    expect(toast).toHaveClass(
      "min-[768px]:bottom-8",
      "min-[768px]:right-8",
      "min-[768px]:left-auto",
    );
  });

  it("keeps copy stable without re-rendering memoized consumers on toast updates", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const clipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: () => Promise.resolve() },
      configurable: true,
    });
    const memoSeen: ReturnType<typeof useCopy>[] = [];
    const liveSeen: ReturnType<typeof useCopy>[] = [];
    const MemoConsumer = memo(function MemoConsumer() {
      const copy = useCopy();
      useEffect(() => {
        memoSeen.push(copy);
      });
      return (
        <button
          type="button"
          onClick={() => {
            void copy("x", "The value");
          }}
        >
          Copy value
        </button>
      );
    });
    function LiveConsumer() {
      const [, setTick] = useState(0);
      const copy = useCopy();
      useEffect(() => {
        liveSeen.push(copy);
      });
      return (
        <button
          type="button"
          onClick={() => {
            setTick((n) => n + 1);
          }}
        >
          Check copy
        </button>
      );
    }
    try {
      render(
        <CopyProvider>
          <MemoConsumer />
          <LiveConsumer />
        </CopyProvider>,
      );
      expect(memoSeen).toHaveLength(1);
      expect(liveSeen).toHaveLength(1);
      const initialCopy = liveSeen[0];
      expect(initialCopy).toBeTypeOf("function");
      expect(memoSeen[0]).toBe(initialCopy);

      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: "Copy value" }));
        await Promise.resolve();
      });
      expect(screen.getByRole("status")).toBeInTheDocument();
      expect(memoSeen).toHaveLength(1);
      act(() => {
        fireEvent.click(screen.getByRole("button", { name: "Check copy" }));
      });
      expect(liveSeen).toHaveLength(2);
      expect(liveSeen[1]).toBe(initialCopy);
      expect(memoSeen).toHaveLength(1);

      act(() => {
        vi.advanceTimersByTime(4000);
      });
      expect(screen.queryByRole("status")).toBeNull();
      expect(memoSeen).toHaveLength(1);
      act(() => {
        fireEvent.click(screen.getByRole("button", { name: "Check copy" }));
      });
      expect(liveSeen).toHaveLength(3);
      expect(liveSeen[2]).toBe(initialCopy);
      expect(memoSeen).toHaveLength(1);
    } finally {
      vi.useRealTimers();
      if (clipboard) Object.defineProperty(navigator, "clipboard", clipboard);
      else Reflect.deleteProperty(navigator, "clipboard");
    }
  });
});
