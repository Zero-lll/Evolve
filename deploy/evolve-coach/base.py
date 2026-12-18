"""Resolve a public, anonymous Docker Hub mirror. Verify every referenced blob."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

work = Path(".venv/evolve-image")
registry = "https://mirror.gcr.io/v2/library/python/"


def digest(file):
    with file.open("rb") as f:
        return "sha256:" + hashlib.file_digest(f, "sha256").hexdigest()


def fetch(key, field="blobs"):
    p = work / key.split(":")[-1]
    if not p.exists() or not key.startswith("sha256:") or digest(p) != key:
        subprocess.run(
            [
                "curl.exe" if sys.platform == "win32" else "curl",
                "-fsSL",
                "--retry",
                "4",
                "--retry-all-errors",
                "--max-time",
                "200",
                "-H",
                "Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json",
                registry + field + "/" + key,
                "-o",
                str(p),
            ],
            check=True,
        )
    if key.startswith("sha256:") and digest(p) != key:
        raise ValueError("integrity check failed")
    return p


def base():
    work.mkdir(parents=True, exist_ok=True)
    pinned = Path(__file__).with_name("base-digest.txt")
    if not pinned.exists():
        index = json.loads(fetch("3.13-slim-bookworm", "manifests").read_bytes())
        sha = next(
            i["digest"]
            for i in index["manifests"]
            if i["platform"]["os"] == "linux"
            and i["platform"]["architecture"] == "amd64"
        )
        pinned.write_text(sha + "\n", "ascii")
    manifest = json.loads(fetch(pinned.read_text().strip(), "manifests").read_bytes())
    config = json.loads(fetch(manifest["config"]["digest"]).read_bytes())
    layers = [fetch(item["digest"]) for item in manifest["layers"]]
    print(
        config["os"],
        config["architecture"],
        len(layers),
        sum(p.stat().st_size for p in layers),
    )
    return config, layers


if __name__ == "__main__":
    base()
