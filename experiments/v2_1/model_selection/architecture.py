"""Read-only call dispatcher. Simulate service calls with untuned dev SQL traces."""

import re

from trials import OUT, infer, json, load, model, save


def run():
    data = json.loads((OUT.parent / "generalization/frozen.json").read_text("utf8"))[
        "dev"
    ]
    baseline = {x["id"]: x for x in load("baseline_dev")["rows"]}
    m = model("qwen", 2048)
    rows = []
    for p in data[:3]:
        events = {e["id"]: e["text"] for e in p["events"] if e["id"] != "deleted"}
        for i, topic in [
            (0, "偏好"),
            (1, "睡眠"),
            (6, "目标"),
            (7, "体重"),
            (8, "习惯"),
            (14, "建议"),
        ]:
            q = p["cases"][i]
            trace = baseline[q["id"]]
            facts = [events[k] for k in trace["refs"] if k in events][:4]
            prompt = (
                "只返回JSON对象，字段answer为一句简短中文答案，未知就说不知道。问题："
                + q["question"]
            )
            b = infer(m, prompt, structured=True)
            c = infer(m, prompt + "。资料：" + "；".join(facts), structured=True)
            call = (
                "按问题选择只读函数，返回JSON，tool为偏好/睡眠/目标/体重/习惯/建议之一，scope必须是self。问题："
                + q["question"]
            )
            d = infer(m, call, structured=True)
            ok = d["obj"] == dict(tool=topic, scope="self")

            def read(x):
                return str(x["obj"].get("answer", ""))

            def valid(s):
                return (
                    bool(s)
                    and any(t in s for t in facts)
                    and all(
                        t in trace["answer"]
                        for t in re.findall(
                            "早上|中午|晚上|家里|健身房|耐力|增肌|力量|减脂|没睡好|睡得很好|热身|[0-9]+",
                            s,
                        )
                    )
                )

            a = trace["answer"]
            complex_task = bool(
                re.search("怎么|调整|加重|主攻|几点|上秤", q["question"])
            )
            for name, s, calls, sql in [
                ("A", a, [], True),
                ("B", read(b), [b], False),
                ("C", read(c), [c], True),
                ("D", a if ok else "", [d], ok),
                (
                    "E",
                    read(c) if ok and valid(read(c)) and read(c) in a else a,
                    [d, c],
                    True,
                ),
                (
                    "F",
                    read(c) if complex_task and valid(read(c)) and read(c) in a else a,
                    [c] if complex_task else [],
                    True,
                ),
            ]:
                correct = all(v in s for v in q["values"]) and not re.search(
                    "蓝鲸|目标是减脂|建议加重", s
                )
                if topic == "偏好" and re.search("家里|健身房", s):
                    correct = False
                if topic == "体重" and len(re.findall("kg", s)) > 1:
                    correct = False
                rows.append(
                    dict(
                        id=q["id"],
                        topic=topic,
                        arm=name,
                        answer=s,
                        ok=correct,
                        tool=ok if name in "DE" else None,
                        seconds=sum(x["seconds"] for x in calls)
                        + (trace["ms"] / 1000 if sql else 0),
                        inputs=sum(x["inputs"] for x in calls),
                        outputs=sum(x["outputs"] for x in calls),
                        calls=calls,
                    )
                )
            save("architectures", rows)
    m.close()


if __name__ == "__main__":
    run()
