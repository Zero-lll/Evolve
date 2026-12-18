"""Measure persistence through two fresh ASGI processes on synthetic local data only."""

import json
import subprocess
import sys
import time
from pathlib import Path


def one(uid):
    from app.services.auth import create_access_token
    from fastapi.testclient import TestClient
    from jose import jwt
    from scripts.evolve_showcase import app

    with TestClient(app, base_url="http://127.0.0.1:18128") as client:
        client.get("/health").raise_for_status()
        if not uid:
            payload = client.post(
                "/__local/start",
                headers={
                    "Origin": "http://127.0.0.1:18128",
                    "X-Evolve-Local": "synthetic",
                },
            )
            payload.raise_for_status()
            uid = jwt.get_unverified_claims(payload.json()["access"])["sub"]
        response = client.get(
            "/api/v1/evolve/insights",
            headers={"Authorization": "Bearer " + create_access_token(uid)},
        )
        response.raise_for_status()
        data = response.json()
        print(
            json.dumps([uid, data["fingerprint"], data["sample"], len(data["profile"])])
        )


def test():
    records = []
    uid = ""
    durations = []
    for _ in range(2):
        t = time.perf_counter()
        data = subprocess.check_output([sys.executable, __file__, "--child", uid])
        durations.append(round((time.perf_counter() - t) * 1000))
        records.append(json.loads(data.splitlines()[-1]))
        uid = records[0][0]
    assert records[0] == records[1] and records[1][2] == 1 and records[1][3] > 0
    result = {
        "process": "fresh FastAPI TestClient processes, persistent local PostgreSQL",
        "including_import_start_request_shutdown_ms": durations,
        "new_profile_in_first": True,
        "same_account_report_and_profile_count": True,
        "sample": records[1][2],
        "docker": False,
    }
    Path(__file__).with_name("results").joinpath("restart.json").write_text(
        json.dumps(result, indent=2) + "\n", "utf8"
    )
    print(result)


if __name__ == "__main__":
    one(sys.argv[2]) if len(sys.argv) > 1 and sys.argv[1] == "--child" else test()
