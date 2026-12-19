"""CloseAI internal synthetic transport. No ambient keys, redirects or SDK retries."""

import asyncio
import hashlib
import json
import os
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import ROUND_CEILING
from decimal import Decimal as D
from pathlib import Path

import httpx
from dotenv import dotenv_values

from app.evolve.provider import Ledger

ROOT = Path(__file__).resolve().parents[3]
PRIVATE = ROOT / ".venv"
BASE = "https://api.openai-proxy.org/v1"
PROMPT = "evolve-3.1.3"
ZONE = timezone(timedelta(hours=8))


def config():
    return dotenv_values(PRIVATE / "v3.env", interpolate=False)


def date_key():
    return datetime.now(ZONE).date().isoformat()


def micros(x):
    return int((D(str(x)) * 1000000).to_integral_value(rounding=ROUND_CEILING))


class Budget(Ledger):
    def __init__(self, path, env):
        super().__init__(path)
        self.total = min(10000000, micros(env.get("EVOLVE_LLM_BUDGET_CNY", 0)))
        self.daily = min(3000000, micros(env.get("EVOLVE_LLM_DAILY_BUDGET_CNY", 0)))
        with closing(sqlite3.connect(path)) as c, c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS closeai(id TEXT PRIMARY KEY, day TEXT, phase TEXT, task TEXT, estimate INTEGER, charged INTEGER, status TEXT)"
            )

    def hold(self, model, amount, phase, task):
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute("BEGIN IMMEDIATE")
            today = date_key()
            total, daily, probe = c.execute(
                """SELECT coalesce(sum(v),0),coalesce(sum(v) filter(where day=?),0),coalesce(sum(v) filter(where phase='probe'),0)
        FROM (SELECT day,phase,coalesce(charged,reserved) v FROM costs JOIN closeai USING(id))""",
                (today,),
            ).fetchone()
            # Explicit one-day synthetic allowance, shared ledger and cumulative cap.
            extra = 0
            if (
                phase == "v34_synthetic"
                and os.getenv("EVOLVE_V34_SYNTHETIC_DAY") == today
            ):
                used = c.execute(
                    "SELECT coalesce(sum(coalesce(charged,reserved)),0) FROM costs JOIN closeai USING(id) WHERE phase='v34_synthetic'"
                ).fetchone()[0]
                if used + amount > 1000000:
                    return None
                extra = 1000000
            if (
                amount <= 0
                or total + amount > self.total
                or daily + amount > self.daily + extra
                or (phase == "probe" and probe + amount > 500000)
            ):
                return None
            rid = uuid.uuid4().hex
            c.execute(
                "INSERT INTO costs(id,model,reserved) VALUES(?,?,?)",
                (rid, model, amount),
            )
            c.execute(
                "INSERT INTO closeai(id,day,phase,task,status) VALUES(?,?,?,?,?)",
                (rid, today, phase, task, "pending"),
            )
            return rid

    def settle(self, rid, inp, out, estimate, status, charged=None):
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute(
                "UPDATE costs SET tokens_in=?,tokens_out=?,actual=? WHERE id=?",
                (inp, out, charged, rid),
            )
            c.execute(
                "UPDATE closeai SET estimate=?,charged=?,status=? WHERE id=?",
                (estimate, charged, status, rid),
            )


def fee(price, inp, out, cache=0):
    # price in original currency per million, scale includes FX and platform multiplier.
    a, b, c, scale = (D(str(price[k])) for k in ("input", "output", "cache", "scale"))
    if min(a, b, scale) <= 0 or c < 0 or not 0 <= cache <= inp or out < 0:
        raise ValueError()
    return int(
        (((inp - cache) * a + cache * c + out * b) * scale).to_integral_value(
            rounding=ROUND_CEILING
        )
    )


def settings_for(model):
    if model not in {"deepseek-v4.1-flash-1017", "deepseek-v4.1-flash-1214"}:
        raise ValueError()
    env = config()
    if (
        env.get("EVOLVE_CLOSEAI_BASE_URL") != BASE
        or env.get("EVOLVE_LLM_PROVIDER") != "closeai"
        or not env.get("EVOLVE_CLOSEAI_API_KEY")
    ):
        raise ValueError()
    rates = json.loads((PRIVATE / "closeai-prices.json").read_text("utf8"))
    price = rates[model]
    if price["verified"] != date_key() or model not in json.loads(
        (PRIVATE / "closeai-models.json").read_text("utf8")
    ):
        raise ValueError()
    return env, price, Budget(PRIVATE / "v3-budget.sqlite", env)


def gate_id(model, price):
    return hashlib.sha256(
        json.dumps([model, price, PROMPT], sort_keys=True).encode()
    ).hexdigest()


async def chat(
    model,
    task,
    messages,
    trace,
    *,
    phase,
    tools=None,
    limit=384,
    plain=False,
    transport=None,
):
    meta = {
        "id": None,
        "model": model,
        "task": task,
        "prompt": PROMPT,
        "status": "disabled",
        "mode": "mock" if transport else "api",
    }
    trace.append(meta)
    t = time.monotonic()
    try:
        env, price, ledger = settings_for(model)
        if not transport and phase != "probe":
            passed = PRIVATE / ("closeai-probed-" + model)
            if not passed.exists() or passed.read_text("utf8") != gate_id(model, price):
                meta["status"] = "probe_required"
                return
        payload = {"model": model, "messages": messages, "max_tokens": limit}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "required"
        elif not plain:
            payload["response_format"] = {"type": "json_object"}
        if model.startswith("deepseek"):
            payload["thinking"] = {"type": "disabled"}
        if model.startswith("qwen"):
            payload["enable_thinking"] = False
        raw = json.dumps(payload, ensure_ascii=False).encode()
        if len(raw) > 7500 or not 1 <= limit <= 768:
            meta["status"] = "size"
            return
        # Bound UTF-8 text plus chat framing; total completion cap includes reasoning.
        n = len(raw) + 1024
        bound = max(fee(price, n, limit), fee(price, n, limit, n))
        rid = ledger.hold(model, bound, phase, task)
        if not rid:
            meta["status"] = "budget"
            return
        meta.update(id=rid, reserved=bound, status="pending")
        async with httpx.AsyncClient(
            trust_env=False, timeout=30, transport=transport
        ) as client:
            resp = await asyncio.wait_for(
                client.post(
                    BASE + "/chat/completions",
                    content=raw,
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": "Bearer " + env["EVOLVE_CLOSEAI_API_KEY"],
                    },
                ),
                32,
            )
        meta["http"] = resp.status_code
        if resp.status_code != 200:
            meta["status"] = {
                400: "parameters",
                401: "authentication",
                402: "balance",
                403: "forbidden",
                404: "unsupported",
                429: "rate",
            }.get(resp.status_code, "platform")
            ledger.settle(rid, None, None, None, meta["status"])
            return
        data = resp.json()
        if data.get("model") in (
            "deepseek-v4.1-flash",
            "deepseek-v4.1-flash-1017",
            "deepseek-v4.1-flash-1214",
        ):
            meta["served"] = data["model"]
        u = data["usage"]
        inp, out = int(u["prompt_tokens"]), int(u["completion_tokens"])
        cache = int(
            (u.get("prompt_tokens_details") or {}).get(
                "cached_tokens", u.get("prompt_cache_hit_tokens", 0)
            )
        )
        estimate = fee(price, inp, out, cache)
        meta.update(
            inputs=inp,
            outputs=out,
            cached=cache,
            estimated_micro_cny=estimate,
            reasoning=(u.get("completion_tokens_details") or {}).get(
                "reasoning_tokens", 0
            ),
        )
        # With no per-request receipt retain the entire reservation.
        ledger.settle(rid, inp, out, estimate, "usage")
        msg = data["choices"][0]["message"]
        if not isinstance(msg, dict):
            raise TypeError()
        meta["status"] = "ok"
        return msg
    except (TimeoutError, httpx.TimeoutException):
        meta["status"] = "timeout"
    except httpx.HTTPError:
        meta["status"] = "network"
    except (
        KeyError,
        IndexError,
        ValueError,
        TypeError,
        ArithmeticError,
        sqlite3.Error,
        OSError,
    ):
        meta["status"] = "invalid_response" if meta["id"] else "configuration"
    finally:
        meta["ms"] = round((time.monotonic() - t) * 1000, 1)
