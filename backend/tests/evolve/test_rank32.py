from app.evolve.personal_ai import feasible
from app.evolve.ranking import automatic, rank


def test_order():
    menu = {
        "C1": ["SHORTEN", [[0, 15, 33, 13]]],
        "C2": ["SWAP", [[0, 15, 33, 9], [2, None, 9, 33]]],
        "C3": ["SWAP", [[0, 15, 33, 17], [3, None, 17, 33]]],
    }
    for d in (menu, dict(reversed(list(menu.items())))):
        assert list(rank(feasible(d))) == ["C2", "C1"]


def test_combined_limits():
    before = [{"sets": 8, "rest": 180}]
    after = [{"sets": 1, "rest": 180}]
    snap = {
        "week": [
            {"date": k, "items": before, "cap": 12, "locked": False, "done": False}
            for k in ("a", "b")
        ]
    }
    one = {"action_type": "SHORTEN", "proposed_plan": {"a": after}}
    both = {"action_type": "SHORTEN", "proposed_plan": {"a": after, "b": after}}
    assert automatic(snap, [one, both]) == [both]
    assert not automatic(snap, [one])
