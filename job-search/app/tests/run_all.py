#!/usr/bin/env python3
"""Run every test file, each in its own process (several start servers and patch module state), and
report one line per file.   python job-search/app/tests/run_all.py   (exits 1 if any file fails)"""
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    failed = []
    for test in sorted(HERE.glob("test_*.py")):
        start = time.monotonic()
        run = subprocess.run([sys.executable, str(test)], cwd=HERE, capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        tail = [line for line in run.stderr.splitlines() if line.startswith(("Ran ", "OK", "FAILED"))]
        print(f"{'ok  ' if run.returncode == 0 else 'FAIL'}  {test.name:<28} {' | '.join(tail)}  ({time.monotonic() - start:.0f}s)")
        if run.returncode:
            failed.append(test.name)
            print("\n".join("      " + line for line in run.stderr.splitlines()[-25:]))
    print(f"\n{'All passed.' if not failed else 'Failed: ' + ', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
