import { expect, it } from "vitest";
import { ownWords } from "./why";

it("leaves a short clear thought as it is", () => {
  for (const says of ["Run the portfolio health, hidden links, crisis replay and events services together.", "The fifth trade is also needed.", "The plain answer at 10.5% is enough."]) expect(ownWords(says)).toBe(says);
});
it("takes only the first sentence", () => expect(ownWords("Past falls are still missing. I need the input fields of the crisis replay.")).toBe("Past falls are still missing."));
it("ends before talk about its own machinery, and marks that it goes on", () =>
  expect(ownWords("The four results cover everything asked, so I can answer with slots, without ranking figures I cannot see.")).toBe("The four results cover everything asked …"));
it("ends at a comma when it is long, never inside a word", () => {
  const says = ownWords("There is no saved portfolio called Main, and using another one instead would not answer the question, so I report this and ask.")!;
  expect(says).toBe("There is no saved portfolio called Main …");
});
it("says nothing rather than names that a person does not know", () => {
  for (const says of ["I need the fields of memory.save before saving.", "The plain answer is ₹12,304 [r1].", null]) expect(ownWords(says)).toBeNull();
});
