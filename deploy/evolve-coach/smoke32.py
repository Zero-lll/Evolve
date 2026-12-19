"""Opt-in local Docker smoke check. Run after docker compose up. Never deploys or removes volumes."""

import concurrent.futures
import json
import statistics
import subprocess
import time
import urllib.request


def docker(*args):
    return subprocess.check_output(
        [
            "docker",
            "compose",
            "-p",
            "evolve32local",
            "-f",
            "deploy/evolve-coach/compose.yml",
            *args,
        ],
        text=True,
    ).strip()


def hit(path="ready"):
    start = time.perf_counter()
    with urllib.request.urlopen("http://127.0.0.1:8000/" + path, timeout=10) as r:
        assert r.status == 200
    return round(1000 * (time.perf_counter() - start), 2)


def ready():
    start = time.monotonic()
    for _ in range(90):
        try:
            hit("health")
            hit()
            return round(time.monotonic() - start, 2)
        except OSError:
            time.sleep(1)
    raise RuntimeError("readiness timeout")


def main():
    service = "evolve-coach"
    cid = docker("ps", "-q", service)
    assert cid
    report = {"initial_wait_s": ready()}
    report["db"] = docker(
        "exec",
        "-T",
        "db",
        "psql",
        "-U",
        "evolve",
        "-Atc",
        "SELECT version_num, '[1,0]'::vector <=> '[0,1]'::vector FROM alembic_version",
    )
    check = """from app.evolve.inference import _encode,_recognizer
from pathlib import Path
import uuid
assert len(_encode('/models','训练'))==512
_recognizer('/models')
path=Path('/.venv/volume-smoke')
path.write_text(uuid.uuid4().hex)
print(path.read_text())"""
    token = docker("exec", "-T", service, "python", "-c", check).splitlines()[-1]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        ms = sorted(pool.map(hit, ["ready"] * 40))
    report.update(
        p50=statistics.median(ms),
        p95=ms[37],
        stats=subprocess.check_output(
            [
                "docker",
                "stats",
                "--no-stream",
                "--format",
                "{{.CPUPerc}} {{.MemUsage}}",
                cid,
            ],
            text=True,
        ).strip(),
    )
    start = time.monotonic()
    docker("restart", service)
    ready()
    report["restart_s"] = round(time.monotonic() - start, 2)
    assert token == docker("exec", "-T", service, "cat", "/.venv/volume-smoke")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
