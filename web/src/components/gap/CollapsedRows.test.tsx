import { render, screen } from "@testing-library/react";
import { CollapsedRows } from "./CollapsedRows";

const rows = (present: readonly boolean[]) => (
  <CollapsedRows
    present={present}
    singular="test"
    plural="tests"
    description="no current ratio supplied"
  >
    <table>
      <tbody>
        <tr>
          <td>First-lien test</td>
          <td>{present[0] ? "0" : "–"}</td>
        </tr>
      </tbody>
    </table>
  </CollapsedRows>
);

it("collapses the eight missing tests to the wording in §1.3 and opens the real rows", () => {
  const { container } = render(rows(Array<boolean>(8).fill(false)));
  const trigger = screen.getByText("8 tests · no current ratio supplied", { exact: true });
  expect(trigger.tagName).toBe("SUMMARY");
  const disclosure = container.querySelector("details");
  expect(disclosure?.open).toBe(false);
  trigger.click();
  expect(disclosure?.open).toBe(true);
  expect(screen.getByRole("table")).toBeVisible();
});

it("does not collapse a written zero or leave an empty disclosure", () => {
  const { container, rerender } = render(rows([true, false]));
  expect(screen.getByRole("cell", { name: "0" })).toBeVisible();
  expect(container.querySelector("details")).toBeNull();
  rerender(rows([]));
  expect(container).toBeEmptyDOMElement();
});
