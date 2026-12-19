"""Assemble a sha256-verified Linux/amd64 Docker archive without a local daemon."""

import gzip
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from base import base, digest, work

here = Path(__file__).resolve().parent
lock = here / "requirements-linux.lock"
site = work / ("packages-" + digest(lock)[7:19])
target = here / "evolve-coach-3.2.0.tar"
tag = "evolve-coach:3.2.0"


def dependencies():
    if (site / ".done").exists():
        return
    platforms = [f"manylinux_2_{minor}_x86_64" for minor in range(36, 16, -1)]
    platforms += ["manylinux2014_x86_64", "manylinux2010_x86_64", "manylinux1_x86_64"]
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--target",
            str(site),
            "--only-binary=:all:",
            "--require-hashes",
            "--no-compile",
            "--no-deps",
            "--python-version",
            "3.13",
            "--implementation",
            "cp",
            "--abi",
            "cp313",
            *(i for p in platforms for i in ("--platform", p)),
            "-r",
            str(lock),
        ],
        check=True,
    )
    (site / ".done").touch()


def normalize(info):
    info.uid = info.gid = info.mtime = 0
    info.uname = info.gname = ""
    info.mode = 0o755 if info.isdir() or ".so" in info.name else 0o644
    return info


def application():
    out = work / "app.tar"
    files = (
        subprocess.check_output(
            [
                "git",
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
                "backend/app",
                "backend/alembic",
                "backend/alembic.ini",
                "backend/scripts/seed_exercises.py",
                "backend/scripts/seed_foods.py",
            ]
        )
        .decode()
        .split("\0")
    )
    with tarfile.open(out, "w") as layer:
        for p in sorted(site.rglob("*")):
            rel = p.relative_to(site)
            if (
                not p.is_file()
                or rel.parts[0] in ("Scripts", "bin", ".done")
                or "tests" in rel.parts
                or p.suffix in (".pyc", ".exe", ".onnx", ".wav")
            ):
                continue
            layer.add(
                p,
                "usr/local/lib/python3.13/site-packages/" + rel.as_posix(),
                filter=normalize,
            )
        state = tarfile.TarInfo(".venv/")
        state.type = tarfile.DIRTYPE
        state.uid = state.gid = 10001
        state.mode = 0o700
        layer.addfile(state)
        for name in sorted(filter(None, files)):
            file = Path(name)
            if file.is_symlink() or file.suffix not in (
                ".py",
                ".md",
                ".json",
                ".jpg",
                ".mp3",
                ".mako",
                ".ini",
            ):
                raise ValueError(name)
            layer.add(
                file, "app/" + file.relative_to("backend").as_posix(), filter=normalize
            )
    return out


def build():
    config, sources = base()
    dependencies()
    layers = []
    hashes = config["rootfs"]["diff_ids"]
    for i, source in enumerate(sources):
        f = work / f"base-{i}.tar"
        if not f.exists() or digest(f) != hashes[i]:
            with gzip.open(source, "rb") as src, f.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
        if digest(f) != hashes[i]:
            raise ValueError(f"base {i}")
        layers.append(f)
    layers.append(application())
    hashes.append(digest(layers[-1]))
    config["config"].update(
        WorkingDir="/app",
        User="10001:10001",
        Cmd=[
            "sh",
            "-ec",
            'if [ "$RUN_DB_MIGRATIONS_ON_STARTUP" = true ]; then python -m alembic upgrade head; fi; exec python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers "$WEB_CONCURRENCY"',
        ],
        ExposedPorts={"8000/tcp": {}},
    )
    config["config"]["Env"] += [
        "PORT=8000",
        "WEB_CONCURRENCY=1",
        "RUN_DB_MIGRATIONS_ON_STARTUP=true",
        "PYTHONUNBUFFERED=1",
        "PYTHONDONTWRITEBYTECODE=1",
        "EVOLVE_MODELS=/models",
    ]
    config["history"].append({"created_by": "Evolve 3.2.0 / Linux wheels + backend"})

    def key(sha):
        return "blobs/sha256/" + sha[7:]

    with tarfile.open(target, "w") as archive:

        def write(data, name=None, kind=None):
            data = json.dumps(data, separators=(",", ":")).encode()
            sha = "sha256:" + hashlib.sha256(data).hexdigest()
            info = tarfile.TarInfo(name or key(sha))
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
            return {
                "mediaType": "application/vnd.oci.image." + str(kind),
                "digest": sha,
                "size": len(data),
            }

        descriptors = []
        for sha, path in zip(hashes, layers, strict=True):
            archive.add(path, key(sha), filter=normalize)
            descriptors.append(
                {
                    "mediaType": "application/vnd.oci.image.layer.v1.tar",
                    "digest": sha,
                    "size": path.stat().st_size,
                }
            )
        descriptor = write(config, kind="config.v1+json")
        manifest = write(
            {
                "schemaVersion": 2,
                "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "config": descriptor,
                "layers": descriptors,
            },
            kind="manifest.v1+json",
        )
        manifest["annotations"] = {
            "io.containerd.image.name": "docker.io/library/" + tag,
            "org.opencontainers.image.ref.name": tag,
        }
        write({"schemaVersion": 2, "manifests": [manifest]}, "index.json")
        write({"imageLayoutVersion": "1.0.0"}, "oci-layout")
        write(
            [
                {
                    "Config": key(descriptor["digest"]),
                    "RepoTags": [tag],
                    "Layers": [key(h) for h in hashes],
                }
            ],
            "manifest.json",
        )
    with tarfile.open(target) as archive:
        for keyname in archive.getnames():
            if keyname.startswith("blobs/"):
                with archive.extractfile(keyname) as f:
                    if (
                        hashlib.file_digest(f, "sha256").hexdigest()
                        != keyname.split("/")[-1]
                    ):
                        raise ValueError(keyname)
    print(target.name, target.stat().st_size, digest(target))


if __name__ == "__main__":
    build()
