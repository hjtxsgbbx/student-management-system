"""Recompute round 13 measurements from raw samples. No load test was run in round 14."""
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    previous = Path(__file__).resolve().parent.parent / "第十三轮"
    print("Historical round 13 MySQL samples only", flush=True)
    subprocess.run([sys.executable, "-B", "-X", "utf8", "verify_samples.py"], cwd=previous, check=True)
