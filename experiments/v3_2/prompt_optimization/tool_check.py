"""Same feasible menus as C. One read-only call, one decision. No user arguments."""

import asyncio
import json
import sys

from compare import ai, cases, closeai, out

tool = {
    "type": "function",
    "function": {
        "name": "read_options",
        "description": "只读已验证的本人候选",
        "parameters": {
            "type": "object",
            "properties": {"scope": {"type": "string", "enum": ["self"]}},
            "required": ["scope"],
            "additionalProperties": False,
        },
    },
}


async def run():
    for i in (2, 3, 5, 6):
        path = out / f"tool-{i}.json"
        if path.exists() or "--live-synthetic" not in sys.argv:
            continue
        _, data, expected = cases[i]
        system, context = ai.build_messages("plan", ai.feasible(data))
        messages = [
            system,
            {"role": "user", "content": "先调用 read_options 获取本人方案再选择。"},
        ]
        trace = []

        async def send(tools=None, messages=messages, trace=trace):
            return await closeai.chat(
                ai.MODEL,
                "plan",
                messages,
                trace,
                phase="v32_tool",
                tools=tools,
                limit=64 if tools else 32,
            )

        row = {"i": i, "protocol": False, "args": False, "ok": False, "trace": trace}
        try:
            msg = await send([tool])
            if not msg:
                break
            (call,) = msg["tool_calls"]
            f = call["function"]
            row["protocol"] = bool(
                call["id"]
                and f["name"] == "read_options"
                and trace[-1].get("served") == ai.MODEL
            )
            row["arguments"] = f["arguments"]
            row["args"] = json.loads(f["arguments"]) == {"scope": "self"}
            if not row["protocol"] or not row["args"]:
                continue
            messages.extend(
                [
                    {"role": "assistant", "content": None, "tool_calls": [call]},
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": context["content"],
                    },
                ]
            )
            msg = await send()
            if not msg:
                break
            row["raw"] = msg["content"]
            answer = json.loads(msg["content"])
            row["ok"] = (
                trace[-1].get("served") == ai.MODEL
                and set(answer) == {"choice"}
                and answer["choice"] in expected
            )
        except (TypeError, KeyError, ValueError):
            pass
        finally:
            path.write_text(
                json.dumps(row, indent=1, ensure_ascii=False) + "\n", "utf8"
            )
            print(
                i,
                row["protocol"],
                row["args"],
                row["ok"],
                trace[-1]["status"],
                flush=True,
            )


if __name__ == "__main__":
    asyncio.run(run())
