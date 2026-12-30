import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { Written } from "./Written";

test("bold, lists and tables of a model are drawn; everything else stays text", () => {
  render(<Written text={"**Monthly payment: ₹1,043,391** [r2]\n\n- Interest: ₹5\n- Paid: ₹6\n\n| Year | Sum |\n|---|---:|\n| 2026 | **₹7** |\n\n<img src=x onerror=alert(1)> and [a](javascript:alert(1))"} />);
  expect(screen.getByText("Monthly payment: ₹10,43,391").tagName).toBe("STRONG");
  expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Interest: ₹5", "Paid: ₹6"]);
  expect(screen.getByRole("columnheader", { name: "Sum" })).toBeTruthy();
  expect(screen.getByRole("cell", { name: "₹7" })).toBeTruthy();
  expect(document.querySelector("img, a")).toBeNull();
  expect(document.body.textContent).toContain("<img src=x onerror=alert(1)>");
});

test("numbered points keep the numbers they were given", () => {
  render(<Written text={"First:\n3. three\n4. four"} />);
  expect(screen.getByRole("list").getAttribute("start")).toBe("3");
});
