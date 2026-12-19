"""Loopback-only host measurements. This is not a container benchmark."""

import asyncio
import json
import math
import os
import statistics
import time
from pathlib import Path
from urllib.parse import urlsplit

import asyncpg
import httpx
from app.evolve.inference import _encode, _recognizer


async def main():
    db = os.environ["DATABASE_URL"].replace("postgresql+asyncpg", "postgresql")
    assert urlsplit(db).hostname == "127.0.0.1" and urlsplit(db).path == "/evolve_dev"
    root = str(Path(".venv/models").resolve())
    report = {"container": False, "fixture": "synthetic", "concurrency": 4}
    start = time.perf_counter()
    vector = _encode(root, "今天只有十分钟")
    report.update(
        embedding_dim=len(vector),
        encoder_ms=round(1000 * (time.perf_counter() - start)),
    )
    start = time.perf_counter()
    _recognizer(root)
    report["asr_load_ms"] = round(1000 * (time.perf_counter() - start))
    con = await asyncpg.connect(db)
    async with con.transaction(readonly=True):
        report["vector"] = await con.fetchval(
            "select extversion from pg_extension where extname='vector'"
        )
        report["distance"] = await con.fetchval(
            "select ($1::text::vector <=> $1::text::vector)", json.dumps(vector)
        )
        report["migration"] = await con.fetchval(
            "select version_num from alembic_version"
        )
    await con.close()
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:18130", timeout=25, trust_env=False
    ) as client:

        async def hit(path):
            t = time.perf_counter()
            response = await client.get(path)
            return response.status_code, round((time.perf_counter() - t) * 1000, 2)

        for path in ("/health", "/ready"):
            times = []
            for _ in range(6):
                times.extend(await asyncio.gather(*(hit(path) for i in range(4))))
            ms = sorted(t for _, t in times)
            report[path] = {
                "ok": sum(s == 200 for s, _ in times),
                "n": len(ms),
                "p50": statistics.median(ms),
                "p95": ms[math.ceil(0.95 * len(ms)) - 1],
            }
    print(report)
    Path(__file__).with_name("host.json").write_text(
        json.dumps(report, indent=2) + "\n", "utf8"
    )


if __name__ == "__main__":
    asyncio.run(main())
