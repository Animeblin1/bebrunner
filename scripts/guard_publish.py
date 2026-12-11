#!/usr/bin/env python3

import subprocess
import sys
from pathlib import Path

MIN_ROWS = 20
MIN_RATIO = 0.5
MIN_ELITE = 3
MAX_DROPS = 0.6


def count_file(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(errors="replace").splitlines() if "socks5://" in line)


def count_committed(path: str) -> int:
    try:
        done = subprocess.run(
            ["git", "show", f"HEAD:{path}"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return 0
    if done.returncode != 0:
        return 0
    return sum(1 for line in done.stdout.splitlines() if "socks5://" in line)


def main() -> int:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "stock.txt")
    fresh = count_file(target)
    previous = count_committed(target.as_posix())
    elite_now = count_file(Path("elite.txt"))
    elite_published = count_committed("elite.txt")
    size_ok = fresh >= MIN_ROWS and (previous == 0 or fresh >= previous * MIN_RATIO)
    elite_ok = (
        elite_now >= MIN_ELITE
        or (elite_published == 0 and elite_now > 0)
        or elite_now >= elite_published * (1 - MAX_DROPS)
    )
    keep = size_ok and elite_ok
    print(
        f"stock now={fresh} published={previous} elite now={elite_now} published={elite_published} "
        f"publish={'yes' if keep else 'no'}"
    )
    return 0 if keep else 3


if __name__ == "__main__":
    sys.exit(main())
