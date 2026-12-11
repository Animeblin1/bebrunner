#!/usr/bin/env python3

import sys
from pathlib import Path


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "elite.txt")
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
    pattern = sys.argv[3] if len(sys.argv) > 3 else "shards/elite-shard-*.txt"
    seen = set()
    for path in sorted(Path(".").glob(pattern)):
        for line in path.read_text(errors="replace").splitlines():
            line = line.strip()
            proxy = line.split()[0] if " " in line else line
            if "socks5://" in proxy or "socks5h://" in proxy:
                seen.add(line)
    ordered = sorted(seen)[:limit]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(ordered) + ("\n" if ordered else ""))
    print(f"merged {len(seen)} unique, wrote {len(ordered)} to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
