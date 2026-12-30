import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Answer } from "../../api/types";
import sample from "../samples/size__risk.position_size.json";
import { Face } from "./Face";

afterEach(cleanup);

describe("trying another risk", () => {
  it("says what it waits for until a new answer comes, even one with the same figures", () => {
    const answer = sample.result.payload as unknown as Answer;
    const view = render(<Face answer={answer} />);
    const slider = screen.getByRole<HTMLInputElement>("slider");
    fireEvent.change(slider, { target: { value: "2" } });
    expect(screen.queryByText("Working it out for 2%")).not.toBeNull();
    view.rerender(<Face answer={{ ...answer }} />);
    expect(screen.queryByText(/Working it out/)).toBeNull();
    expect(slider.value).toBe("2");
  });
});

describe("a trade sold first", () => {
  it("says sell, and marks the ladder so the higher stop is drawn on top", () => {
    const base = sample.result.payload as unknown as Answer;
    const facts = base.facts.map((f) => (f.label === "Stop" ? { ...f, value: 1575 } : f));
    render(<Face answer={{ ...base, facts }} />);
    expect(document.querySelector("[data-up]")?.textContent).toMatch(/^Sell at.*Stop at/);
  });
});
