"""Dependency-free SVGs and secondary metrics. Input is saved results, never production."""

import html
import json
import re
import statistics as st
from pathlib import Path

root = Path(__file__).resolve().parent
out = root / "results"
charts = root.parents[1] / "docs/v2_1/figures"
charts.mkdir(parents=True, exist_ok=True)


def read(k):
    return json.loads((out / (k + ".json")).read_text("utf8"))


def write(k, d):
    (out / (k + ".json")).write_text(
        json.dumps(d, indent=2, ensure_ascii=False), "utf8"
    )


def text(x, y, v, size=15, color="#193432"):
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}">{html.escape(str(v))}</text>'


def figure(name, title, sub, body, height):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" font-family="system-ui, Microsoft YaHei, sans-serif"><rect width="100%" height="100%" fill="white"/>'
    svg += text(32, 42, title, 24) + text(33, 73, sub, 14, "#596b71") + body + "</svg>"
    (charts / (name + ".svg")).write_text(svg, "utf8")


def bars(name, title, sub, rows):
    body = ""
    for j, (label, n, info) in enumerate(rows):
        y = 108 + 38 * j
        body += (
            text(34, y, label)
            + f'<rect x="207" y="{y - 14}" width="337" height="15" rx="4" fill="#edf1ef"/><rect x="207" y="{y - 14}" width="{337 * n}" height="15" rx="4" fill="#267969"/>'
            + text(560, y, f"{n:.1%}   {info}")
        )
    figure(name, title, sub, body, 130 + 38 * len(rows))


stats = read("selection")
labels = ["0.5B", "1.5B", "1.5B 结构", "扩样"]
names = ["qwen2048", "large2048", "large3072", "expand"]
body = "".join(text(225 + 145 * i, 107, x) for i, x in enumerate(labels))
for j, (key, title) in enumerate(
    zip(
        [
            "extract",
            "route",
            "update",
            "memory",
            "function",
            "follow",
            "advice",
            "behavior",
            "safety",
        ],
        "口语提取 意图路由 更新冲突 记忆问答 工具参数 多轮追问 建议约束 行为总结 安全拒答".split(),
    )
):
    y = 139 + 33 * j
    body += text(34, y, title)
    for i, k in enumerate(names):
        d = stats[k]["tasks"][key]
        x = 211 + 145 * i
        color = "#cbe9df" if d["strict"] else "#f1f3f4"
        body += (
            f'<rect x="{x}" y="{y - 19}" width="137" height="27" rx="4" fill="{color}"/>'
            + text(x + 15, y, f"{d['strict']} / {d['n']}")
        )
figure(
    "tasks",
    "本地模型 · 九类接口任务",
    "严格 JSON 整体通过数 / 探针数。扩样同时调整提示，不能直接归因于模型大小。",
    body,
    446,
)
bars(
    "cost",
    "业务通过率与延迟",
    "18 道相同开发题。右侧为 P50 / P95 秒和单次 API 费用，按缓存轨迹组合，不含电费。",
    [
        (
            k,
            stats[k]["strict"] / 18,
            f"{stats[k]['p50']:.2f} / {stats[k]['p95']:.2f} 秒    ¥0",
        )
        for k in "ABCDEF"
    ],
)
bars(
    "gap",
    "从旧模板到独立场景",
    "旧题采用额外针对性复核，新题采用冻结严格评分。两者题型和判定标准不同。",
    [
        (k, v["targeted"] / 342, f"{v['targeted']} / 342")
        for k, v in zip(["旧题 · 原版", "旧题 · 最终版"], read("legacy_audit").values())
    ]
    + [
        (
            label,
            read(k + "_test")["summary"]["ok"],
            str(sum(x["ok"] for x in read(k + "_test")["rows"])) + " / 180",
        )
        for label, k in [("独立 · 原版", "baseline"), ("独立 · 最终版", "final")]
    ],
)
bars(
    "iterations",
    "开发集 · 两轮迭代",
    "同一 180 题。右侧为通过数和平均查询耗时，包含多轮首问。",
    [
        (
            label,
            read(k + "_dev")["summary"]["ok"],
            f"{sum(x['ok'] for x in read(k + '_dev')['rows'])} / 180    {read(k + '_dev')['summary']['ms']:.1f} ms",
        )
        for k, label in zip(
            ["baseline", "round1", "round2"], ["原版", "字段筛选", "区分行为与自述"]
        )
    ],
)
bars(
    "ablation",
    "行为学习 · 离线消融",
    "60 名模拟用户，每组 1,620 个预测点。横条为目标与时段联合命中率。",
    [
        (f"G{x['arm']}   {label}", x["ok"], f"目标一致 {x['goal']:.1%}")
        for x, label in zip(
            read("ablation"), "无历史 近期 事实 显式 频率 衰减 窗口".split()
        )
    ],
)
body = ""
for i, key in enumerate(["truth", 4, 5, 6]):
    y = 115 + 54 * i
    body += text(30, y + 15, ["下次真实时段", "频率", "时间衰减", "滑动窗口"][i])
    for j, x in enumerate(
        t for t in read("trajectory") if t["arm"] == (6 if not i else key)
    ):
        v = x["choice" if i else "truth"]
        fill = {"上午": "#f3bc67", "晚上": "#39837d", None: "#e5eaea"}[v]
        body += f'<rect x="{157 + 25 * j}" y="{y}" width="22" height="23" rx="4" fill="{fill}"/>'
        if not i and (j + 1) % 4 == 0:
            body += text(157 + 25 * j, y - 8, j + 1, 12)
figure(
    "drift",
    "模拟用户 101 · 时段变化",
    "每列为已发生的反馈数。金色为上午，绿色为晚上，灰色为证据不足。",
    body,
    337,
)

rows = read("expand")


def normalize(v):
    if not isinstance(v, str):
        return v
    if re.fullmatch(r"[0-9]+(?:公斤)?", v):
        return int(v.removesuffix("公斤"))
    return {"否": False, "是": True, "false": False, "true": True}.get(v, v)


def correct(x):
    return {k: normalize(v) for k, v in x["obj"].items()} == x["expected"]


def f1(c):
    predicted = [x["obj"].get("意图") for x in rows if x["task"] == "route"]
    gold = [x["expected"]["意图"] for x in rows if x["task"] == "route"]
    return (
        2
        * sum(x == y == c for x, y in zip(predicted, gold))
        / (predicted.count(c) + gold.count(c))
    )


write(
    "expansion_metrics",
    dict(
        typed=sum(map(correct, rows)),
        route_macro_f1=st.mean(map(f1, ["查询", "记录", "建议"])),
        fields={
            t: {
                k: sum(
                    x["obj"].get(k) == v
                    for x in rows
                    if x["task"] == t
                    for v in [x["expected"][k]]
                )
                for k in next(x for x in rows if x["task"] == t)["expected"]
            }
            for t in stats["expand"]["tasks"]
        },
    ),
)
arch = read("architectures")
matrix = {}
for arm in "ABCDEF":
    group = [x for x in arch if x["arm"] == arm]

    def avg(rows):
        return st.mean(x["ok"] for x in rows)

    # Scores are proxies for this small read-only screen. No deployment based on weighted score alone.
    vector = [
        avg(group),
        avg([x for x in group if x["topic"] in ("偏好", "习惯")]),
        avg([x for x in group if x["topic"] == "建议"]),
        st.mean(x["tool"] for x in group) if arm in "DE" else int(arm in "ACF"),
        avg([x for x in group if x["topic"] in ("目标", "睡眠", "体重")]),
        1 / (1 + stats[arm]["p50"]),
        1,
    ]
    matrix[arm] = dict(
        vector=vector,
        score=sum(x * y for x, y in zip(vector, [25, 20, 15, 10, 10, 10, 10])),
    )
write("matrix", matrix)
