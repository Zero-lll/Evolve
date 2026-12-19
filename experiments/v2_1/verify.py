"""Read-only checks for the reported results, without loading a model or a database."""

import ast
import hashlib
import json
import re
from pathlib import Path
from xml.etree import ElementTree

from generalization.freeze import make

base = Path(__file__).resolve().parent
docs = base.parents[1] / "docs/v2_1"


def result(name):
    return json.loads((base / "results" / (name + ".json")).read_text("utf8"))


def verify():
    raw = (base / "generalization/frozen.json").read_text("utf8")
    assert (
        hashlib.sha256(raw.encode()).hexdigest()
        == "e13dd9a5e4e740a6161a9b1c85d02b012e23916a86e02c82b61e997fa3d9e29a"
    )
    data = json.loads(raw)
    assert data == {s: [make(s, i) for i in range(10)] for s in ["dev", "test"]}
    for name in ["user", "id"]:

        def keys(group):
            return {
                p["user"] if name == "user" else q["id"].split("/")[1]
                for p in group
                for q in p["cases"]
            }

        assert not keys(data["dev"]) & keys(data["test"])
    for split in ("dev", "test"):
        expected = [q["id"] for p in data[split] for q in p["cases"]]
        for tag in (
            ("baseline", "round1", "round2")
            if split == "dev"
            else ("baseline", "final", "release")
        ):
            run = result(tag + "_" + split)
            assert [r["id"] for r in run["rows"]] == expected
            assert (
                round(sum(r["ok"] for r in run["rows"]) / len(expected), 4)
                == run["summary"]["ok"]
            )
    for frozen, release, key in [
        ("final_test", "release_test", "ok"),
        ("legacy_test", "release_legacy_test", "correct"),
    ]:

        def signature(name):
            return [(x["id"], x["answer"], x[key]) for x in result(name)["rows"]]

        assert signature(frozen) == signature(release)
    assert len(result("product")) == 8
    assert len(result("architectures")) == 108
    assert len(result("expand")) == 27
    for p in base.rglob("*.py"):
        ast.parse(p.read_text("utf8"))
    for p in docs.glob("*.md"):
        for url in re.findall(r"\]\(([^)]+)\)", p.read_text("utf8")):
            assert url.startswith("https://") or (docs / url).is_file(), url
    for p in docs.glob("figures/*.svg"):
        ElementTree.parse(p)
    print(
        "Verified frozen history, splits, release parity, model samples and report links."
    )


if __name__ == "__main__":
    verify()
