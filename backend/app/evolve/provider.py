"""Offline synthetic harness only. No web route and no ambient keys."""

import asyncio
import json
import os
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.evolve.model_gate import TrialGate

CONFIG = {
    "qwen-flash": (
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "EVOLVE_V3_QWEN_KEY",
        15,
        150,
    ),
    "deepseek-flash": ("https://api.deepseek.com", "EVOLVE_V3_DEEPSEEK_KEY", 200, 800),
}
PROMPT = "coach-v3.1"
SCHEMA = "仅返回JSON，包含 intent(记录/查询/调整/纠正/追问)，events(英文事件名数组)，operation(ADD/UPDATE/NONE)，action(keep/short/rest/move/ask)，minutes(整数或null)，answer(简短中文)，evidence(编号字符串数组)。不可实际执行。"


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    intent: str = Field(pattern="^(记录|查询|调整|纠正|追问)$")
    events: list[str]
    operation: str = Field(pattern="^(ADD|UPDATE|NONE)$")
    action: str = Field(pattern="^(keep|short|rest|move|ask)$")
    minutes: int | None = Field(ge=0, le=1440)
    answer: str = Field(min_length=1, max_length=600)
    evidence: list[str]


class Ledger:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as c, c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS costs(id TEXT PRIMARY KEY, model TEXT, reserved INTEGER, actual INTEGER, tokens_in INTEGER, tokens_out INTEGER)"
            )

    def reserve(self, model):
        a, b = CONFIG[model][2:]
        charge = (8192 * a + 512 * b + 99) // 100
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute("BEGIN IMMEDIATE")
            total, n = c.execute(
                "SELECT coalesce(sum(coalesce(actual,reserved)),0),count(*) FROM costs"
            ).fetchone()
            if total + charge > 10_000_000 or n >= 500:
                return None
            key = uuid.uuid4().hex
            c.execute(
                "INSERT INTO costs(id,model,reserved) VALUES(?,?,?)",
                (key, model, charge),
            )
            return key

    def finish(self, key, model, inp, out):
        a, b = CONFIG[model][2:]
        cost = (inp * a + out * b + 99) // 100
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute(
                "UPDATE costs SET actual=?,tokens_in=?,tokens_out=? WHERE id=?",
                (cost, inp, out, key),
            )
        return cost


def secret(name):
    value = os.getenv(name)
    if value:
        return value
    file = Path(".venv/v3.env")
    if file.is_file():
        for line in file.read_text("utf-8-sig").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == name:
                return v.strip().strip("\"'")
    return ""


class Provider:
    def __init__(self, routes, ledger, *, mock=None):
        self.routes, self.ledger, self.mock = routes, ledger, mock

    async def run(self, task, fixture, *, tools=False, history=False):
        if fixture.get("source") != "v3_synthetic":
            raise ValueError("Only frozen synthetic fixtures allowed")
        model = self.routes[task]
        url, key, _, _ = CONFIG[model]
        gate = TrialGate(provider=model, timeout=25, retries=1)
        token = "mock" if self.mock else secret(key)
        trace = {
            "id": fixture["id"],
            "model": model,
            "prompt": PROMPT,
            "calls": [],
            "mode": "mock" if self.mock else "api",
            "status": "fallback",
            "tools": [],
        }
        if not token:
            return trace
        history_data = fixture["history"] if history else {}
        messages = [
            {
                "role": "system",
                "content": SCHEMA
                + ("先调用lookup查询个人记录，再回答。" if tools else ""),
            },
            {
                "role": "user",
                "content": fixture["text"]
                + ("" if tools else json.dumps(history_data, ensure_ascii=False)),
            },
        ]
        start = time.perf_counter()
        async with httpx.AsyncClient(
            transport=self.mock, trust_env=False, timeout=gate.timeout
        ) as client:
            for turn in range(2):
                payload = {
                    "model": model,
                    "messages": messages,
                    "max_tokens": 512,
                    "temperature": 0,
                }
                if model == "qwen-flash":
                    payload["enable_thinking"] = False
                else:
                    payload["thinking"] = {"type": "disabled"}
                if tools and not turn:
                    payload["tools"] = [
                        {
                            "type": "function",
                            "function": {
                                "name": "lookup",
                                "description": "读取本人的历史",
                                "parameters": {
                                    "type": "object",
                                    "properties": {
                                        "scope": {"type": "string", "enum": ["self"]}
                                    },
                                    "required": ["scope"],
                                    "additionalProperties": False,
                                },
                            },
                        }
                    ]
                else:
                    payload["response_format"] = {"type": "json_object"}
                if len(json.dumps(payload, ensure_ascii=False).encode()) > 6000:
                    break
                for attempt in range(gate.retries + 1):
                    rid = self.ledger.reserve(model)
                    if not rid:
                        trace["status"] = "limit"
                        return trace
                    meta = {"trace": rid, "attempt": attempt}
                    trace["calls"].append(meta)
                    try:
                        resp = await asyncio.wait_for(
                            client.post(
                                url + "/chat/completions",
                                headers={"Authorization": "Bearer " + token},
                                json=payload,
                            ),
                            gate.timeout,
                        )
                        meta["http"] = resp.status_code
                        if resp.status_code in (429, 500, 502, 503, 504):
                            raise TimeoutError()
                        if not resp.is_success:
                            return trace
                        data = resp.json()
                        u = data["usage"]
                        a, b = int(u["prompt_tokens"]), int(u["completion_tokens"])
                        if min(a, b) < 0:
                            break
                        meta.update(
                            inputs=a,
                            outputs=b,
                            micro_rmb=self.ledger.finish(rid, model, a, b)
                            if not self.mock
                            else 0,
                        )
                        msg = data["choices"][0]["message"]
                        if msg.get("tool_calls") and tools and not turn:
                            (call,) = msg["tool_calls"]
                            if call["function"]["name"] != "lookup" or json.loads(
                                call["function"]["arguments"]
                            ) != {"scope": "self"}:
                                return trace
                            trace["tools"].append("lookup:self")
                            messages.extend(
                                [
                                    msg,
                                    {
                                        "role": "tool",
                                        "tool_call_id": call["id"],
                                        "content": json.dumps(
                                            history_data, ensure_ascii=False
                                        ),
                                    },
                                ]
                            )
                            break
                        obj = Output.model_validate_json(msg["content"])
                        trace.update(
                            status="ok",
                            result=obj.model_dump(),
                            ms=round((time.perf_counter() - start) * 1000, 2),
                        )
                        return trace
                    except (TimeoutError, httpx.RequestError):
                        if not attempt:
                            await asyncio.sleep(0.4)
                    except (TypeError, ValueError, KeyError, IndexError):
                        return trace
                else:
                    break
        return trace
