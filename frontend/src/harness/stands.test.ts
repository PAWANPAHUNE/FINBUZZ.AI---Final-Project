import { expect, it } from "vitest";
import { areOff } from "./models";
import { howMany, runsOf } from "./SettingsPage";

const on = { off: null }, off = { off: "no key is saved" }, models = (worker_alive: boolean, ...limits: { off: string | null }[]) => ({ worker_alive, limits }) as never;

it("does not say that everything runs while prices or models stand still", () => {
  expect(runsOf(models(true, on), [])).toBe("Yes. Services, prices, models and schedules all work.");
  expect(runsOf(models(true, off, off), ["The fetch program is not running, so nothing is renewed until Finbuzz is started."])).toBe("Not all of it. Services work, but new prices are not fetched, and no AI model can be asked.");
  expect(runsOf(models(false, on), [])).toMatch(/^No\./);
});
it("calls the models off only when none is left", () => { expect(areOff([on, off])).toBe(false); expect(areOff([off])).toBe(true); expect(areOff([])).toBe(false); });
it("counts a source that nobody needed apart from one that is off", () => expect(howMany(["works", "works", "not asked", "off", "not used"])).toBe("2 work now. 1 not needed yet, 1 switched off."));
