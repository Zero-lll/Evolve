"""Synthetic menus. Independent labels by construction, before inference."""

import json
import random
from pathlib import Path


def generate():
    rng = random.Random(362077)
    cases = []
    for i in range(36):
        d = rng.randrange(3)
        b, c = sorted(rng.sample(range(d + 1, 7), 2))
        cap = rng.randrange(11, 39)
        long = cap + rng.randrange(9, 32)
        short = cap - rng.randrange(0, 7)
        swap = ["SWAP", [[d, cap, long, short], [b, long, short, long]]]
        shift = ["POSTPONE", [[d, cap, long, 0], [c, None, 0, long]]]
        rotate = [
            "RESCHEDULE",
            [
                [d, cap, long, short],
                [b, short + 3, short, short + 3],
                [c, None, short + 3, long],
            ],
        ]
        cut = ["SHORTEN", [[d, cap, long, short]]]
        reduce = ["REDUCE", [[d, cap, long, cap]]]
        bad = [
            "SWAP",
            [[d, cap, long, short], [b, long - rng.randrange(1, 7), short, long]],
        ]
        options, gold = [
            ([swap, shift], "P"),
            ([shift, cut], "P"),
            ([rotate], "P"),
            ([cut, reduce], "T"),
            ([reduce], "T"),
            (
                [
                    [
                        "SHORTEN",
                        [[d, cap, long, short], [c, cap - 1, long - 1, short - 1]],
                    ]
                ],
                "T",
            ),
            ([bad, shift, cut], "P"),
            ([bad, cut], "T"),
            ([bad, ["SHORTEN", [[d, cap, long, cap + rng.randrange(1, 6)]]]], "K"),
        ][i % 9]
        rng.shuffle(options)
        pairs = list(zip(rng.sample(["C1", "C2", "C3", "C4"], len(options)), options))
        for j in range(1 + int(len(options) > 1)):
            cases.append(
                dict(
                    case=i,
                    reverse=bool(j),
                    group="filtered" if i % 9 < 6 else "stress",
                    menu=dict(pairs[:: 1 - 2 * j]),
                    gold=gold,
                )
            )
    rng.shuffle(cases)
    return cases


if __name__ == "__main__":
    Path(__file__).with_name("held.json").write_text(
        json.dumps(generate(), separators=(",", ":")) + "\n", encoding="utf8"
    )
