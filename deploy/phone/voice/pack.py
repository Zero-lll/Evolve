"""Compatibility entry point for speech packaging."""
import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parents[3] / "tools/wechat/package_speech.py"), run_name="__main__")
