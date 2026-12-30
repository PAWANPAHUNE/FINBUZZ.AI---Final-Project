"""The relative strength of five shares, worked out line by line from the saved closes.

    PYTHONPATH=src:. python experiments/e11_originals/by_hand.py <folder> INFY RELIANCE ...

Close divided by the close 63, 126, 189 and 252 trading days before, minus 1, weighted 40, 20, 20
and 20 percent. Uses no code of the original and none of Finbuzz's screens. Beside it stands what
Finbuzz says for the same list and day.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from compare import Desk, saved, world

from finbuzz.services.screens import strength

BACK, WEIGHTS = (63, 126, 189, 252), (0.4, 0.2, 0.2, 0.2)


def main() -> None:
    held = saved(Path(sys.argv[1]))
    prices, splits, index, _ = held
    five, day = sys.argv[2:7], index[-1][0]
    calendar = [r[0] for r in index if r[0] <= day]
    lines = []
    for symbol in five:
        close = {}
        for on, _o, _h, _l, c, _v in prices[symbol]:
            for ex_day, factor in splits.get(symbol, []):
                c = c / factor if on < ex_day else c
            close[on] = c
        rises = [100 * (close[day] / close[calendar[-1 - n]] - 1) for n in BACK]
        whole = sum(w * r for w, r in zip(WEIGHTS, rises, strict=True))
        lines.append((whole, symbol, rises))
    lines.sort(reverse=True)
    answer = strength.relative_strength(
        Desk(world(*held, date(2026, 12, 25))),
        strength.StrengthInput(symbols=five, on=day, top=5),
    )
    ours = {r[1]: r for r in answer.tables[0].rows}
    print(f"{day}  days used: {', '.join(str(calendar[-1 - n]) for n in BACK)}")
    for place, (whole, symbol, rises) in enumerate(lines, 1):
        print(place, symbol, *(f"{r:7.2f}" for r in rises), f"weighted {whole:7.2f}",
              "| Finbuzz: rank", ours[symbol][0], "weighted", ours[symbol][4])  # fmt: skip


if __name__ == "__main__":
    main()
