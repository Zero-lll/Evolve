"""Local synthetic speech, cold inference, storage and read concurrency."""

import asyncio, time, json, os, statistics, psutil, sys
from pathlib import Path
from datetime import timedelta
from sqlalchemy import text
from replay import scratch, catalog, seed, OUT, Memory, settings
from app.evolve.inference import embed, transcribe
from app.evolve.memory import now
from app.evolve.recall import recall
from app.evolve.extraction import normalize, extract
from extract_eval import EX, END


def distance(s, t):
    row = list(range(len(t) + 1))
    for i, c in enumerate(s, 1):
        out = [i]
        for j, b in enumerate(t, 1):
            out.append(min(row[j] + 1, out[-1] + 1, row[j - 1] + (c != b)))
        row = out
    return row[-1]


def speech():
    cases = json.loads((OUT.parent / "speech.json").read_bytes())
    rows = []
    for i, raw in enumerate(cases):
        data = Path(f".venv/speech-lab/{i}.wav").read_bytes()
        start = time.perf_counter()
        pred = transcribe(data)
        a, b = normalize(raw), normalize(pred)
        rows.append(
            dict(
                expected=raw,
                actual=pred,
                seconds_audio=round((len(data) - 44) / 32000, 3),
                ms=round((time.perf_counter() - start) * 1000, 2),
                edits=distance(a, b),
                length=len(a),
                blockers=extract(pred, END, EX)[1],
            )
        )
    return dict(
        rows=rows,
        normalized_cer=sum(x["edits"] for x in rows) / sum(x["length"] for x in rows),
    )


async def run():
    settings.EVOLVE_MODELS = os.path.abspath(".venv/models")
    p = psutil.Process()
    start = time.perf_counter()
    cpu = time.process_time()
    vector = await embed("习惯")
    assert vector is not None
    report = dict(
        cold_embedding_ms=(time.perf_counter() - start) * 1000,
        speech=speech(),
        reads=[],
    )
    async with scratch() as (factory, schema):
        uid = "synthetic-owner"
        async with factory() as db:
            await catalog(db)
            await seed(db, dict(user=uid, weekly_target=3))
        texts = [
            f"我喜欢在{place}用{item}训练"
            for place in ["家里", "公园", "操场", "健身房"]
            for item in ["哑铃", "弹力带", "壶铃", "杠铃"]
        ]
        vs = [await embed(t) for t in texts]
        moment = now()

        async def call(i):
            before = time.perf_counter()
            async with factory() as db:
                rows, _, mode = await recall(
                    db,
                    uid,
                    ["喜欢什么", "器材", "偏好"][i % 3],
                    topics=["preference"],
                    moment=moment,
                )
                assert rows and all(r.user_id == uid for r in rows) and mode == "hybrid"
            return round((time.perf_counter() - before) * 1000, 3)

        last = 0
        for count in (100, 1000, 5000):
            async with factory() as db:
                for i in range(last, count):
                    db.add(
                        Memory(
                            user_id=uid,
                            memory_key=str(i),
                            kind="semantic",
                            occurred_at=moment - timedelta(hours=i),
                            confirmed_at=moment,
                            embedding=vs[i % 16],
                            value_data=dict(topic="preference", evidence=texts[i % 16]),
                        )
                    )
                    if i % 250 == 249:
                        await db.flush()
                await db.commit()
                if "--analyze" in sys.argv:
                    await db.execute(text("ANALYZE agent_memories"))
                    await db.commit()
                size = await db.scalar(
                    text("select pg_total_relation_size('agent_memories')")
                )
            last = count
            for parallel in (1, 4):
                startq = time.perf_counter()
                lat = []
                for j in range(0, 24, parallel):
                    lat.extend(
                        await asyncio.gather(*(call(i) for i in range(j, j + parallel)))
                    )
                report["reads"].append(
                    dict(
                        rows=count,
                        bytes=size,
                        concurrency=parallel,
                        qps=24 / (time.perf_counter() - startq),
                        p50=statistics.median(lat),
                        p95=sorted(lat)[22],
                        ms=lat,
                    )
                )
    report.update(
        seconds=time.perf_counter() - start,
        cpu_s=time.process_time() - cpu,
        peak_bytes=getattr(p.memory_info(), "peak_wset", p.memory_info().rss),
    )
    (
        OUT
        / (
            "resources_repeat.json"
            if "--repeat" in sys.argv and "--analyze" in sys.argv
            else "resources_analyzed.json"
            if "--analyze" in sys.argv
            else "resources_idle.json"
            if "--idle" in sys.argv
            else "resources.json"
        )
    ).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf8")
    print(report["speech"]["normalized_cer"], report["peak_bytes"])


if __name__ == "__main__":
    asyncio.run(run())
