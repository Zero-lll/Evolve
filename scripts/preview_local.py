"""Launch the local Windows design review on this workstation, without exposing admin credentials."""

import os
import secrets
import subprocess
import time
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv"
CLUSTER = Path(os.environ["LOCALAPPDATA"]) / "EvolveLocal16"
PG = CLUSTER / "Library" / "bin" / "pg_ctl.exe"
URL = "http://127.0.0.1:18126/"


def ready():
    try:
        req = Request(URL + "api/v1/demo", headers={"X-Evolve-Preview": "local"})
        with urlopen(req, timeout=2) as response:
            return b'"exercises"' in response.read()
    except OSError:
        return False


def main():
    if ready():
        print(URL)
        return
    cmd = [str(PG), "-D", str(CLUSTER / "localdata")]
    if subprocess.run([*cmd, "status"], capture_output=True, check=False).returncode:
        subprocess.run(
            [*cmd, "-o", "-p 55438 -h 127.0.0.1", "-l", str(CLUSTER / "local.log"), "start"], check=True
        )
    password = (CLUSTER / "preview.pass").read_text(encoding="ascii").strip()
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA"}
    }
    # The review service gets a fresh signing key for each process.
    env.update(
        {
            "DATABASE_URL": f"postgresql+asyncpg://evolve_preview:{password}@127.0.0.1:55438/evolve_demo",
            "SECRET_KEY": secrets.token_hex(32),
            "EVOLVE_MODELS": str(ENV / "models"),
            "EVOLVE_PLAN_PROPOSALS": "true",
            "AGENT_ASYNC_WORKER_ENABLED": "false",
            "PYTHONUTF8": "1",
        }
    )
    with (ENV / "preview.log").open("w", encoding="utf8") as log:
        proc = subprocess.Popen(
            [str(ENV / "Scripts" / "python.exe"), "-m", "scripts.evolve_demo"],
            cwd=ROOT / "backend",
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    for _ in range(30):
        if proc.poll() is not None:
            break
        time.sleep(0.5)
        if ready():
            print(URL)
            return
    raise SystemExit("Preview unavailable. Check .venv/preview.log.")


if __name__ == "__main__":
    main()
