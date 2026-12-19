"""Run only fixed non-personal prompts with the shared 0.50 CNY probe sublimit."""

import asyncio
import json
from pathlib import Path

from app.evolve import agent31, closeai


async def main():
    trace = []
    status = {}
    for kind, prompt in [
        ("plain", "请用一句中文问候。"),
        ("json", "只返回JSON对象，键ok的值为true。"),
    ]:
        msg = await closeai.chat(
            agent31.MODEL,
            kind,
            [dict(role="user", content=prompt)],
            trace,
            phase="probe",
            plain=kind == "plain",
            limit=64,
        )
        status[kind] = False
        if not msg:
            break
        try:
            status[kind] = (
                bool(msg["content"])
                if kind == "plain"
                else json.loads(msg["content"]) == {"ok": True}
            )
        except (ValueError, KeyError, TypeError):
            pass
    if all(status.values()):

        async def read(focus):
            return dict(
                today="2026-05-04",
                d1="明天有37分钟原计划",
                options={"s": ["SHORTEN", "2026-05-05", "精简至17分钟"]},
            )

        status["tool"] = bool(
            await agent31.run_turn(
                "规划", "明天只能练20分钟", read, trace, phase="probe"
            )
        )
    if status.get("tool") and all(status.values()):
        _, price, _ = closeai.settings_for(agent31.MODEL)
        (closeai.PRIVATE / ("closeai-probed-" + agent31.MODEL)).write_text(
            closeai.gate_id(agent31.MODEL, price), "utf8"
        )
    result = dict(
        status=status, trace=trace, provider="CloseAI", mode="experimental_llm"
    )
    target = (
        Path(__file__).parents[1]
        / "results"
        / ("probe-" + (trace[0]["id"] or "offline") + ".json")
    )
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf8")
    print(status, [x["status"] for x in trace])


if __name__ == "__main__":
    asyncio.run(main())
