// Mounts the dot field for the answer keys. Not a test file.
import { render } from "@testing-library/react";
import { StrictMode } from "react";
import { vi } from "vitest";
import { DotField } from "./DotField";

export function mount(strict = false) {
  const onSwept = vi.fn();
  const tree = (sweeping: boolean) => {
    const field = <DotField sweeping={sweeping} onSwept={onSwept} />;
    return strict ? <StrictMode>{field}</StrictMode> : field;
  };
  const view = render(tree(false));
  const sweep = () => {
    view.rerender(tree(true));
  };
  return { onSwept, sweep, unmount: view.unmount };
}
