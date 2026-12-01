import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SelectMenu } from "./select-menu";

afterEach(cleanup);

const options = [
  { value: "a", label: "Alpha" },
  { value: "b", label: "Beta" },
];

it("draws nothing without options", () => {
  const { container } = render(
    <SelectMenu label="Sector" options={[]} value={null} onChange={vi.fn()} />,
  );
  expect(container.firstChild).toBeNull();
});

it("shows Select when nothing is chosen and names the control", () => {
  render(<SelectMenu label="Sector" options={options} value={null} onChange={vi.fn()} />);
  const button = screen.getByRole("button", { name: /Sector/ });
  expect(button).toHaveTextContent("Select");
});

it("hides the label text but keeps the accessible name", () => {
  render(
    <SelectMenu label="Sector" labelHidden options={options} value={null} onChange={vi.fn()} />,
  );
  expect(screen.queryByText("Sector")).toBeNull();
  expect(screen.getByRole("button", { name: /Sector/ })).toBeInTheDocument();
});
