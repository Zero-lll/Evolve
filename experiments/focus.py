"""Post-hoc prompt/budget probe on dev only. Reuse M5's exact retrieved IDs."""

import json
import random
import re
import statistics
import time

from generate import pairs
from llama_cpp import Llama
from retrieval import OUT, inputs


def run():
    original = json.loads((OUT / "ablation_dev.json").read_bytes())
    references = {
        x["id"]: x["evidence"] for x in original["rows"] if x["method"] == "M5"
    }
    model = Llama(
        model_path=".venv/models/qwen.gguf",
        n_ctx=768,
        n_threads=2,
        seed=42,
        verbose=False,
        chat_format="chatml",
    )
    cases = []
    for profile, truth in pairs("dev"):
        history = inputs(profile)
        lookup = {x["id"]: x for x in history}
        for q in truth["questions"]:
            if q["id"] not in references:
                continue
            question = q["question"]
            ctx = "".join(
                f"{lookup[i]['date']} {lookup[i]['text']}。"
                for i in references[q["id"]]
            )
            # Only deliver aggregate facts when the user asks about them.
            if "每周" in question:
                days = {
                    x["date"]
                    for x in history
                    if x["topic"] == "workout" and 1 <= x["age"] <= 28
                }
                ctx = (
                    f"过去四周出勤 {len(days)} 天，平均 {len(days) / 4:g} 次/周。" + ctx
                )
            if "下一练" in question:
                tired = any(
                    x["active"] and x["age"] < 3 and re.search("没睡好|很累", x["text"])
                    for x in history
                )
                ctx = "当前调整建议为" + ("不加重" if tired else "维持") + "。" + ctx
            for budget in (48, 160):
                cases.append((q, ctx, budget))
    random.Random(42).shuffle(cases)
    rows = []
    for q, ctx, budget in cases:
        tok = model.tokenize(ctx.encode(), add_bos=False)
        ctx = model.detokenize(tok[:budget]).decode("utf8", "ignore")
        start = time.perf_counter()
        response = model.create_chat_completion(
            messages=[
                {
                    "role": "system",
                    "content": "只回答问题中的一项。按记录给出最新的关键词或数字。没有所问内容就答未知。",
                },
                {
                    "role": "user",
                    "content": f"个人记录：{ctx}\n问题：{q['question']}\n简答：",
                },
            ],
            max_tokens=14,
            temperature=0,
            seed=42,
        )
        elapsed = (time.perf_counter() - start) * 1000
        reply = response["choices"][0]["message"]["content"].strip()
        value = q["answer"]
        if value is None:
            ok = "未知" in reply or "没有" in reply
        elif type(value) in (float, int):
            ok = float(value) in [float(v) for v in re.findall(r"\d+(?:\.\d+)?", reply)]
        else:
            ok = value in reply
        rows.append(
            {
                "id": q["id"],
                "budget": budget,
                "truncated": len(tok) > budget,
                "reply": reply,
                "gold": value,
                "correct": ok,
                "tokens": response["usage"]["total_tokens"],
                "ms": round(elapsed, 2),
            }
        )
    summary = {}
    for b in (48, 160):
        sub = [r for r in rows if r["budget"] == b]
        summary[b] = {
            "n": len(sub),
            "correct": sum(r["correct"] for r in sub),
            "truncated": sum(r["truncated"] for r in sub),
            "p50": statistics.median(r["ms"] for r in sub),
            "p95": sorted(r["ms"] for r in sub)[int(0.95 * len(sub))],
            "tokens": sum(r["tokens"] for r in sub),
        }
    (OUT / "focus_dev.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2)
        + "\n",
        "utf8",
    )
    print(summary)


if __name__ == "__main__":
    run()
