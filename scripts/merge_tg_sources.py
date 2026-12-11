#!/usr/bin/env python3

import base64
import json
import os
import sys
import urllib.request
from pathlib import Path

REPO = os.environ.get("TG_REPO", "")
FILES = ("socks_sources.txt", "sources_verified.txt")


def fetch_source(repo: str, name: str) -> str:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    url = f"https://api.github.com/repos/{repo}/contents/{name}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "User-Agent": "bebrunner"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode())
    return base64.b64decode(data["content"]).decode(errors="replace")


def main() -> int:
    if not REPO:
        print("TG_REPO env var is not set, skipping private source pull")
        return 0
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "tg_sources.txt")
    lines = []
    for name in FILES:
        try:
            text = fetch_source(REPO, name)
        except Exception as exc:
            print(f"  {name}: {exc}")
            continue
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("https://"):
                lines.append(line)
    uniq = sorted(set(lines))
    out.write_text("\n".join(uniq) + "\n")
    print(f"wrote {len(uniq)} unique source urls to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
