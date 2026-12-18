"""Loopback API acceptance on a throwaway identity. No real voice or credentials."""

import json
import time
import uuid
from pathlib import Path

import httpx

origin = "http://127.0.0.1:18128"
prefix = "/api/v1/evolve"


def run():
    with httpx.Client(base_url=origin, trust_env=False, timeout=60.0) as client:
        access = (
            client.post(
                "/__local/start",
                headers={"origin": origin, "x-evolve-local": "synthetic"},
            )
            .raise_for_status()
            .json()["access"]
        )
        client.headers.update({"Authorization": "Bearer " + access})
        flow = uuid.uuid4().hex

        def post(path, **body):
            return client.post(prefix + path, json=body).raise_for_status()

        start = time.monotonic()
        post("/voice-start", flow=flow)
        wav = Path(".venv/speech-lab/0.wav").read_bytes()
        speech = (
            client.post(
                prefix + "/transcribe",
                content=wav,
                headers={"Content-Type": "audio/wav"},
            )
            .raise_for_status()
            .json()
        )
        ms = round(1000 * (time.monotonic() - start))
        draft = post(
            "/preview", source="voice", flow=flow, text=speech["text"], duration_ms=ms
        ).json()
        assert draft["proposal_id"] and draft["events"][0]["fields"]["weight_kg"] == 60

        def decide(d):
            return post(
                "/preview/" + d["proposal_id"] + "/decision",
                action="confirm",
                expected_version=d["version"],
            ).json()

        saved = decide(draft)
        assert decide(draft)["memory_ids"] == saved["memory_ids"]

        def query():
            return post("/coach", question="上次卧推多少公斤？").json()["history"][0][
                "max_weight_kg"
            ]

        assert query() == 60
        update = post("/preview", text="刚才说错了，不是60公斤，是65公斤。").json()
        assert update["events"][0]["operation"] == "UPDATE" and query() == 60
        decide(update)
        assert query() == 65
        erase = post("/preview", text="刚才那条记录帮我撤销。").json()
        assert erase["events"][0]["operation"] == "DELETE"
        decide(erase)
        assert query() not in (60, 65)
        report = {
            "synthetic": True,
            "fixture": "speech.json[0]",
            "transcript": speech["text"],
            "voice_start_and_transcription_ms": ms,
            "previewed_kg": 60,
            "decision_replay": True,
            "corrected_kg": 65,
            "after_delete_kg": query(),
        }
        print(report)
        Path(__file__).with_name("results").joinpath("smoke.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf8"
        )


if __name__ == "__main__":
    run()
