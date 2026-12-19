import hashlib
import json
import math
import platform
import re
import statistics as st
from pathlib import Path

import llama_cpp
from trials import load, save


def summary(rows):
    times = sorted(x["seconds"] for x in rows)
    first = [x["first"] for x in rows if x.get("first") is not None]
    n = len(rows)
    return dict(
        n=n,
        strict=sum(x["ok"] for x in rows),
        p50=st.median(times),
        p95=times[math.ceil(0.95 * n) - 1],
        ttft=st.median(first) if first else None,
        inputs=sum(x["inputs"] for x in rows),
        outputs=sum(x["outputs"] for x in rows),
        over12=sum(x["seconds"] > 12 for x in rows),
        fee=0,
    )


def cleaned(x):
    try:
        return (
            json.loads(re.sub(r"^```(?:json)?|```$", "", x["raw"].strip()))
            == x["expected"]
        )
    except ValueError:
        return False


def report():
    stats = {}
    for name in ("qwen2048", "large2048", "large3072", "expand"):
        rows = load(name)
        stats[name] = dict(
            summary(rows),
            peak_sample_bytes=max(x["rss"] for x in rows),
            cpu=rows[-1]["cpu"],
            unfenced=sum(map(cleaned, rows)),
            tasks={
                task: dict(
                    n=len(group),
                    strict=sum(x["ok"] for x in group),
                    field_f1=st.mean(x["f1"] for x in group),
                )
                for task in sorted({x["task"] for x in rows})
                if (group := [x for x in rows if x["task"] == task])
            },
        )
    results = load("architectures")
    assert len(results) == 108
    for arm in "ABCDEF":
        rows = [x for x in results if x["arm"] == arm]
        stats[arm] = dict(
            summary(rows),
            tools=[x["tool"] for x in rows if x["tool"] != None],
            calls=sum(len(x["calls"]) for x in rows),
        )
    save("selection", stats)

    def sha(p):
        with p.open("rb") as fd:
            return hashlib.file_digest(fd, "sha256").hexdigest()

    save(
        "environment",
        dict(
            platform=platform.platform(),
            cpu=platform.processor(),
            python=platform.python_version(),
            llama=llama_cpp.__version__,
            models={p.name: sha(p) for p in Path(".venv/models").glob("*.gguf")},
        ),
    )


if __name__ == "__main__":
    report()
