"""Compatibility entry point. Use tools/wechat/package_coach.py in new scripts."""
import runpy
import sys
from pathlib import Path

tools = Path(__file__).resolve().parents[2] / "tools/wechat"
if __name__ == "__main__":
    runpy.run_path(str(tools / "package_coach.py"), run_name="__main__")
else:
    sys.path.insert(0, str(tools))
    from package_coach import *  # noqa: F403
