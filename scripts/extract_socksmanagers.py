#!/usr/bin/env python3

import json
import sys
import urllib.request
from pathlib import Path

HOSTS = [
    "50.187.86.135:8080",
    "50.187.86.167:8080",
    "50.187.86.180:8080",
    "50.187.86.198:8080",
    "50.187.87.231:8080",
    "50.187.86.142:8080",
    "50.187.86.159:8080",
    "50.187.86.173:8080",
    "50.187.86.230:8080",
    "50.187.87.132:8080",
    "50.187.87.140:8080",
    "50.187.87.223:8080",
]


def fetch_status(host: str):
    url = f"http://{host}/api/status"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode(errors="replace"))


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "socksmanagers.txt")
    lines = []
    for host in HOSTS:
        try:
            data = fetch_status(host)
        except Exception as exc:
            print(f"  {host}: {exc}")
            continue
        base = data.get("base_port")
        for entry in data.get("proxies") or []:
            if not entry.get("healthy"):
                continue
            port = entry.get("port")
            if not base or not port:
                continue
            lines.append(f"socks5://{host.split(':')[0]}:{port}")
    uniq = sorted(set(lines))
    out.write_text("\n".join(uniq) + ("\n" if uniq else ""))
    print(f"wrote {len(uniq)} healthy manager proxies to {out}")
    for line in uniq[:5]:
        print(" ", line)
    return 0 if uniq else 1


if __name__ == "__main__":
    sys.exit(main())
