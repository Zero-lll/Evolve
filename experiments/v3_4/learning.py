"""Compare old majority and new corroboration on the same 512 histories."""

from itertools import product

from v3_3.weeks import replay


def recent(states):
    matches = [i for i, x in enumerate(states) if x in ("full", "part")]
    if len(matches) < 2:
        return False
    i, j = matches[:2]
    return i <= 1 and j - i <= 2 and states[i] == states[j] == "full"


for kind in ("SWAP", "POSTPONE"):
    prior = current = gained = retired = 0
    for states in product(("full", "part", "none", "other"), repeat=4):
        old = states.count("full") - states.count("part") >= 2
        new = replay(states, kind, expected=recent(states))
        prior += old
        current += new
        gained += new and not old
        retired += old and not new
    print(kind, prior, current, gained, retired)
