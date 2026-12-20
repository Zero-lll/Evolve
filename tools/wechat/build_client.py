"""Build the Evolve WeChat client for 练完随手记. No credential files are packaged."""
from pathlib import Path
import argparse
import json
import re
import shutil
import subprocess

import imageio_ffmpeg

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def build(appid, origin):
    assert re.fullmatch(r"wx[a-z0-9]{16}", appid)
    assert re.fullmatch(r"https://[a-z0-9.-]+", origin)
    out = ROOT / ".venv" / "wx-phone"
    app = out / "app"
    media = app / "media"
    media.mkdir(exist_ok=True, parents=True)
    project = dict(appid=appid, projectname="Evolve-Phone", compileType="miniprogram",
                   miniprogramRoot="app/", setting=dict(urlCheck=True, es6=True,
                   minified=True, uploadWithSourceMap=False, enhance=True,
                   minifyWXSS=True, minifyWXML=True))
    (out / "project.config.json").write_text(json.dumps(project), "utf8")
    expected = set()
    for filename in ["home.json", "app.json", "app.js", "home.wxml", "home.wxss", "home.js", "logic.js", "voice.js", "outbox.js", "privacy.js"]:
        target = app / filename
        expected.add(target)
        shutil.copyfile(ROOT / "apps" / "wechat" / filename, target)
    for js in (app/"home.js", app/"voice.js"):
        js.write_text(js.read_text("utf8").replace("__PHONE_ORIGIN__", origin), "utf8")
    for i, name in enumerate("lilies sunset almond iris rhone afterglow tide spring meadow summer-night".split()):
        src = ROOT / "backend/app/evolve/media" / (name + (".jpg" if i < 5 else ".mp3"))
        args = (["-vf", "scale=780:-2", "-q:v", "6", "-frames:v", "1"] if i < 5 else
                ["-ac", "1", "-ar", "24000", "-b:a", "48k", "-t", "32"])
        target = media / src.name
        expected.add(target)
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i", str(src),
                        *args, str(target)], check=True)
    if expected != {file for file in app.rglob("*") if file.is_file()}:
        raise RuntimeError("Unexpected file in app directory. Check before uploading.")
    print(sum(file.stat().st_size for file in expected), "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("appid")
    parser.add_argument("origin")
    args = parser.parse_args()
    build(args.appid, args.origin)
