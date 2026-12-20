"""Run the historical V4 test command against the current suite."""
import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parents[2] / "tests/wechat/test_planning.py"), run_name="__main__")
