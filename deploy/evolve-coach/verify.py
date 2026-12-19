"""Verify local archives and emit a portable receipt. Does not run a container."""

import hashlib
import json
import tarfile
import zipfile
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[1]
out = root / "experiments/results/artifacts.json"
report = {}


def record(path):
    with path.open("rb") as stream:
        report[path.name] = {
            "bytes": path.stat().st_size,
            "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
        }


def valid(name):
    return (
        not name.startswith("/")
        and not any(
            k in name.split("/") for k in ("..", ".git", ".venv", "__pycache__")
        )
        and not Path(name).name.startswith(".env")
        and not name.endswith(
            (
                ".sqlite",
                ".pem",
                ".key",
                ".sqlite3",
                ".gguf",
                ".onnx",
                ".db",
                ".pyc",
                ".wav",
            )
        )
    )


def packages():
    commit = None
    for pkg, required in [
        (here / "evolve-h5-2.0.0.zip", ["index.html"]),
        (
            here / "evolve-weapp-2.0.0.zip",
            ["dist/app.json", "project.config.json", "dist/build-info.json"],
        ),
        (
            here.parent / "cloudbase/evolve-backend-2.0.0.zip",
            [
                "app/build_metadata.json",
                "Dockerfile",
                "requirements-evolve.txt",
                "alembic/versions/0035_evolve_events.py",
            ],
        ),
    ]:
        with zipfile.ZipFile(pkg) as z:
            assert not z.testzip()
            names = {n.removeprefix("./"): n for n in z.namelist()}
            assert all(i in names for i in required)
            assert all(valid(i) and not i.endswith("evolve_showcase.py") for i in names)
            if "project.config.json" in names:
                assert (
                    json.loads(z.read(names["project.config.json"]))["appid"]
                    == "touristappid"
                )
            for info in ["dist/build-info.json", "app/build_metadata.json"]:
                if info not in names:
                    continue
                meta = json.loads(z.read(names[info]).decode("utf-8-sig"))
                assert not meta["source_dirty"] and meta["build_version"] == "2.0.0"
                if commit:
                    assert commit == meta["build_commit"]
                commit = meta["build_commit"]
        record(pkg)
    report["wechat_and_backend_commit"] = commit


def image():
    path = here / "evolve-coach-3.2.0.tar"
    with tarfile.open(path) as archive:

        def get(name):
            return json.load(archive.extractfile(name))

        image = get("manifest.json")[0]

        def key(desc):
            return "blobs/sha256/" + desc["digest"].split(":")[1]

        oci = get(key(get("index.json")["manifests"][0]))
        assert [key(i) for i in oci["layers"]] == image["Layers"]
        assert key(oci["config"]) == image["Config"]
        cfg = get(image["Config"])
        assert cfg["os"] == "linux" and cfg["architecture"] == "amd64"
        assert cfg["config"]["User"] == "10001:10001"
        assert [x["digest"] for x in oci["layers"]] == cfg["rootfs"]["diff_ids"]
        assert image["RepoTags"] == ["evolve-coach:3.2.0"]
        for name in archive.getnames():
            if name.startswith("blobs/"):
                with archive.extractfile(name) as src:
                    assert (
                        hashlib.file_digest(src, "sha256").hexdigest()
                        == name.split("/")[-1]
                    )
        with tarfile.open(
            fileobj=archive.extractfile(image["Layers"][-1]), mode="r:"
        ) as app:
            names = app.getnames()
            from re import search

            ca = "usr/local/lib/python3.13/site-packages/certifi/cacert.pem"
            assert all(n in (".venv", ca) or valid(n) for n in names)
            assert app.getmember(".venv").isdir()
            assert b"PRIVATE KEY" not in app.extractfile(ca).read()
            for n in names:
                if n.startswith("app/") and n.endswith((".py", ".ini", ".md", ".json")):
                    assert not search(
                        rb"sk-[A-Za-z0-9_-]{24,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[A-Za-z0-9]{30,}",
                        app.extractfile(n).read(),
                    ), n
            assert all(
                "app/" + p in names
                for p in (
                    "app/main.py",
                    "app/evolve/patterns.py",
                    "alembic.ini",
                    "scripts/seed_exercises.py",
                    "scripts/seed_foods.py",
                )
            )
            for item in names:
                if item.startswith("app/"):
                    f = root / "backend" / item[4:]
                    assert f.read_bytes() == app.extractfile(item).read(), item
            report["checked_runtime_files"] = sum(n.startswith("app/") for n in names)
    record(path)
    report["docker_engine_tested"] = False


if __name__ == "__main__":
    out = root / "experiments/v3_2/deployment_benchmark/image.json"
    out.parent.mkdir(exist_ok=True, parents=True)
    image()
    out.write_text(json.dumps(report, indent=2) + "\n", "utf8")
    print("Archive integrity and source parity OK")
