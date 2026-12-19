"""Replay archived decisions only. Never recover missing output by guessing."""

import json
from collections import Counter
from pathlib import Path

root = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(path.read_text("utf8"))


rows = []
issues = [
    ("评测", "目标日与原始日混用，延期和重排边界不清", "同时校验源、目标与动作映射"),
    ("模型", "优先精简，未利用可互换的短日", "先保留完整训练再比较改动量"),
    ("模型", "只看明天，未处理已占用日", "验证原训练去向"),
    ("评测", "旧评分只看一个日期，不能证实联合覆盖", "比对两个限时日及其组数"),
    ("模型", "低意愿被视为取消或保持", "先询问，不写入"),
    ("评测", "心情好不必推导进阶，唯一参考答案过强", "分开评估主动提示和执行"),
    ("模型", "完成后仍产生动作或未显式保持", "区分过去和未来"),
    ("模型", "没有选择换序", "只提供相关操作"),
    ("模型", "长期频率与这周安排混淆", "长期建议另行确认"),
    ("模型", "未保留已锁定日期", "服务端锁定过滤"),
]
v = root / "v3_1"
local = read(v / "results/F_local_held.json")["rows"]
for i, q in enumerate(read(v / "planning_agent/held.json")[:10]):
    for arm in "BCDEF":
        f = v / f"results/paired_{arm}{q['id']}.json"
        a = read(f)
        group, why, fix = issues[i]
        if a["answer"] is None and a["trace"][-1]["status"] != "ok":
            group, why, fix = (
                "工程",
                "工具或结构化返回失败，首个可观察断点为 " + a["trace"][-1]["status"],
                "缩小输出协议，保存失败状态",
            )
        elif i == 2 and a["action"] == "RESCHEDULE":
            group, why, fix = "评测", "offset 为目的日，旧评分要求源日", "双日期校验"
        elif i in (5, 8) and arm == "B":
            group, why, fix = "工程", "B 未提供相应历史", "按任务补充最小历史"
        rows.append(
            {
                "case": q,
                "arm": arm,
                "original": str(f.relative_to(root).as_posix()),
                "output": a,
                "local_reference": local[i],
                "tool_context": {
                    "memory": arm != "B", "limits": arm in "DEF", "menu": arm == "F"
                },
                "failure": not a["action_ok"],
                "group": group if not a["action_ok"] else "旧评分命中",
                "why": why if i == 3 or not a["action_ok"] else "动作与起始偏移通过旧评分",
                "fix": fix,
            }
        )
for name in ("two_limits", "swap", "zero_time", "cannot_fit"):
    a = read(root / "p0" / f"{name}.json")
    rows.append(
        {
            "case": name,
            "output": a,
            "failure": not a["ok"],
            "group": "命中" if a["ok"] else "模型" if name == "swap" else "工程",
            "why": "未优先完整互换"
            if name == "swap"
            else "全不可行菜单压力测试"
            if not a["ok"]
            else "覆盖两日",
            "fix": "过滤后再排序",
        }
    )
out = root / "v3_2/results"
out.mkdir(exist_ok=True)
counts = Counter(r["group"] for r in rows if r["failure"])
print(counts)
(out / "archive.json").write_text(
    json.dumps({"counts": counts, "rows": rows}, ensure_ascii=False, indent=1) + "\n",
    "utf8",
)
