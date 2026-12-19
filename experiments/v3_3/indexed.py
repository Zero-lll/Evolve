"""Index every answer to avoid silently shifting omitted choices."""

import asyncio
import json
import re
import sys
from pathlib import Path

from app.evolve import closeai
from app.evolve.agent31 import MODEL
from transfer import cases, rules

out = Path(__file__).with_name("indexed_result.json")


async def main():
    if not out.exists() and "--live-synthetic" in sys.argv:
        messages = [
            {
                "role": "system",
                "content": rules.split("只返回")[0]
                + "逐题回答，必须返回JSON对象，键为题号1至12，值为单个选项字母。",
            },
            {
                "role": "user",
                "content": "\n".join(f"{i}.{t}" for i, (t, _) in enumerate(cases, 1)),
            },
        ]
        trace = []
        msg = await closeai.chat(
            MODEL, "indexed", messages, trace, phase="v33_synthetic", limit=112
        )
        meta = trace[-1]
        if not msg:
            print(meta["status"])
            return
        raw = msg.get("content") or ""
        try:
            pairs = json.loads(raw, object_pairs_hook=list)
            data = dict(pairs)
            valid = (
                len(pairs) == len(data) == len(cases)
                and set(data) == {str(i) for i in range(1, 13)}
                and all(isinstance(x, str) and x in set("KQSRT") for x in data.values())
            )
        except (ValueError, TypeError):
            valid = False
        choices = "".join(data[str(i)] for i in range(1, 13)) if valid else "invalid"
        result = {
            "choices": choices,
            "length": len(raw),
            "trace": {k: v for k, v in meta.items() if k != "id"},
        }
        if re.fullmatch(r'[{}"0-9:, KQSRT\\s]+', raw):
            result["raw"] = raw
        with out.open("x", encoding="utf8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
            f.write("\n")
    if out.exists():
        report = json.loads(out.read_text("utf8"))
        print(report)
        if report["choices"] != "invalid":
            print(
                "misses",
                [
                    i
                    for i, ((_, gold), x) in enumerate(
                        zip(cases, report["choices"], strict=True), 1
                    )
                    if x != gold
                ],
            )


if __name__ == "__main__":
    asyncio.run(main())
