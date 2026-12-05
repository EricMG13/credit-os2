// G-28: a card the chip leaves empty is gone from the page's navigator as well as from the page.
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { renderModulePage } from "../../answerKey.fixture";
import { ltmCp1 } from "../fixtures/mutations";

afterEach(cleanup);

const nav = () => within(screen.getByRole("list", { name: "On this page" }));
const chip = (name: string) => screen.getByRole("radio", { name });

it("the On this page list drops Cash conversion under LTM and lists it again under FY", () => {
  renderModulePage("CP-1", "Financial foundation", ltmCp1());
  expect(nav().getByRole("button", { name: /^Cash conversion/ })).toBeVisible();
  fireEvent.click(chip("LTM"));
  expect(nav().queryByRole("button", { name: /^Cash conversion/ })).toBeNull();
  expect(screen.queryByRole("region", { name: "Cash conversion" })).toBeNull();
  fireEvent.click(chip("FY"));
  expect(nav().getByRole("button", { name: /^Cash conversion/ })).toBeVisible();
  expect(screen.getByRole("region", { name: "Cash conversion" })).toBeVisible();
});
