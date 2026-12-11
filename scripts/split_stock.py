#!/usr/bin/env python3

import sys
from pathlib import Path


def main() -> int:
    raw_path = Path(sys.argv[1] if len(sys.argv) > 1 else "raw.txt")
    elite, standard = [], []
    for raw in raw_path.read_text(errors="replace").splitlines():
        line = raw.strip()
        if line.endswith(" elite"):
            proxy = line[: -len(" elite")].strip()
            if "socks5://" in proxy:
                elite.append(proxy)
        elif line.endswith(" standard"):
            proxy = line[: -len(" standard")].strip()
            if "socks5://" in proxy:
                standard.append(proxy)
    elite = sorted(set(elite))
    standard = sorted(set(standard) - set(elite))
    Path("elite.txt").write_text("\n".join(elite) + ("\n" if elite else ""))
    Path("standard.txt").write_text("\n".join(standard) + ("\n" if standard else ""))
    print(f"elite {len(elite)}, standard {len(standard)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
