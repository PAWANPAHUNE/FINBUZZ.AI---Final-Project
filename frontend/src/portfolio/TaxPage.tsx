import { Face, SoldLots } from "../faces/tax/Face";
import { money } from "../lib/figures";
import { FeaturePage, type Look } from "../page/FeaturePage";
import { Blank, OpenWord } from "../page/Sentence";

const plain = (text: string | undefined) => (text ?? "").replaceAll(",", "");
const trades = (text: string | undefined) => (text ?? "").split("\n").filter((l) => /\d{4}-\d\d-\d\d/.test(l));

const looks: Look[] = [
  {
    id: "tax.india", name: "Tax on what I sold", button: "What do I owe?", works: "Matching every sale",
    says: (of, more) => <>In the year <Blank path="year" name="Financial year" empty="this year" />, from <OpenWord onOpen={more}>{of.sent.file ? "my file" : `these ${trades(of.sent.trades).length} trades`}</OpenWord>, with <Blank path="dividends" name="Dividends of the year" before="₹" empty="0" /> of dividends.</>,
    picture: "How the gains become the tax",
    steps: () => [
      { name: "A deposit or a bond?", to: "?look=income.compare" },
      { name: "Sell now or wait?", to: "/app/c/tax.if_i_sell" },
    ],
    job: (g) => `I live in India. My trades, as symbol, day, side, number and price: ${trades(g.sent.trades).join("; ")}. Work out my tax for ${g.sent.year || "this financial year"}, with the gains and the free amount used.`,
    behind: (g) => [{ name: "How long each was held", show: () => <SoldLots answer={g.answer} /> }],
  },
  {
    id: "income.compare", name: "Deposit, bond or fund", button: "Which leaves the most?", works: "Taking off the tax",
    says: <>I put away <Blank path="amount" name="Money to put away" before="₹" /> until <Blank path="until" name="The day you need it" />: a deposit at <Blank path="deposit_rate" name="Interest of the deposit" after="%" />, a bond that pays <Blank path="bond_coupon" name="Interest of the bond" after="%" /> for <Blank path="bond_price" name="Price of the bond" before="₹" />, or a debt fund at <Blank path="fund_return" name="Assumed return of the fund" after="%" />. My highest tax rate is <Blank path="top_rate" name="Your highest tax rate" after="%" />.</>,
    picture: "What each way leaves in your hand after tax",
    steps: () => [
      { name: "Plan a goal with it", to: "/app/portfolio/goals" },
      { name: "Tax on what I sold", to: "?" },
    ],
    job: (g) => `I put away ${money(plain(g.sent.amount))} until ${g.sent.until}. Compare a deposit at ${g.sent.deposit_rate}%, a bond that pays ${g.sent.bond_coupon}% for ${g.sent.bond_price}, and a debt fund at ${g.sent.fund_return}%, after tax at ${g.sent.top_rate}%. Say which leaves the most and what could change that.`,
  },
];

export const TaxPage = () => <FeaturePage of="tax" Face={Face} looks={looks} />;
