import json
from pathlib import Path

root = Path(__file__).parent
svg = [
    '<svg xmlns="http://www.w3.org/2000/svg" width="740" height="256" viewBox="0 0 740 256"><rect width="740" height="256" fill="white"/><g font-family="sans-serif" fill="#234338"><text x="20" y="34" font-size="20">冻结测试 · 动作与约束联合通过率</text>'
]
for i, (arm, label) in enumerate(
    [("P0", "固定计划"), ("P1", "V2.1 映射"), ("P5", "V3 本地")]
):
    data = json.loads((root / f"results/{arm}_test.json").read_text("utf8"))
    n = len(data["rows"])
    count = sum(x["ok"] for x in data["rows"])
    assert round(count / n, 5) == data["summary"]["ok"]
    y = 62 + i * 50
    color = "#27755d" if i == 2 else "#7c918b"
    svg.append(
        f'<text x="20" y="{y + 18}">{arm}  {label}</text><rect x="160" y="{y}" width="390" height="24" fill="#edf2ef"/><rect x="160" y="{y}" width="{390 * count / n}" height="24" fill="{color}"/><text x="565" y="{y + 18}">{count}/{n} · {count / n:.2%}</text>'
    )
svg.append(
    '<text x="20" y="230" font-size="14">16 名合成用户 · 每人 12 个决策点 · 未调用外部模型</text></g></svg>'
)
(root.parents[1] / "docs/v3/comparison.svg").write_text("".join(svg), "utf8")
